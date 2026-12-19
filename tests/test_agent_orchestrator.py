import json
from types import SimpleNamespace

import pytest

import backend.agent.orchestrator as orchestrator


class FakeResponses:
    """Simulate the OpenAI Responses API."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)

        if not self.responses:
            raise AssertionError("No simulated response is available.")

        return self.responses.pop(0)


class FakeClient:
    """Simulate an OpenAI client."""

    def __init__(self, responses):
        self.responses = FakeResponses(responses)


def make_response(output=None, output_text=""):
    """Create a simulated Responses API response."""

    return SimpleNamespace(
        output=output or [],
        output_text=output_text,
    )


def make_function_call(
    name="profile_patient_data",
    arguments="{}",
    call_id="call_test_123",
):
    """Create a simulated model function call."""

    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=arguments,
        call_id=call_id,
    )


@pytest.fixture(autouse=True)
def configure_agent(monkeypatch):
    """Use deterministic settings without reading the local .env file."""

    settings = SimpleNamespace(
        model="test-model",
        max_tool_iterations=3,
    )

    monkeypatch.setattr(
        orchestrator,
        "get_agent_settings",
        lambda: settings,
    )


def test_agent_returns_direct_model_answer():
    client = FakeClient([
        make_response(output_text="Hello. I can help with data quality.")
    ])

    result = orchestrator.run_agent(
        "Hello",
        client=client,
    )

    assert result["status"] == "completed"
    assert result["answer"] == "Hello. I can help with data quality."
    assert result["tool_calls"] == []
    assert result["tool_rounds"] == 0

    assert len(client.responses.requests) == 1


def test_agent_executes_tool_and_returns_final_answer(monkeypatch):
    tool_result = {
        "data_quality": {
            "total_records": 1050,
            "missing_phone": 50,
        }
    }

    executed_tools = []

    def fake_execute_tool(tool_name, arguments):
        executed_tools.append((tool_name, arguments))
        return tool_result

    monkeypatch.setattr(
        orchestrator,
        "execute_tool",
        fake_execute_tool,
    )

    function_call = make_function_call()

    client = FakeClient([
        make_response(output=[function_call]),
        make_response(
            output_text="The database contains 1,050 patient records."
        ),
    ])

    result = orchestrator.run_agent(
        "Profile the patient data.",
        client=client,
    )

    assert result["status"] == "completed"
    assert "1,050 patient records" in result["answer"]

    assert executed_tools == [
        ("profile_patient_data", {})
    ]

    assert result["tool_calls"] == [
        {
            "tool_name": "profile_patient_data",
            "status": "success",
        }
    ]

    assert result["tool_rounds"] == 1
    assert len(client.responses.requests) == 2

    second_request_input = client.responses.requests[1]["input"]

    assert second_request_input[0] is function_call

    tool_output = second_request_input[1]

    assert tool_output["type"] == "function_call_output"
    assert tool_output["call_id"] == "call_test_123"
    assert json.loads(tool_output["output"]) == tool_result


def test_agent_rejects_invalid_json_arguments(monkeypatch):
    executed_tools = []

    def fake_execute_tool(tool_name, arguments):
        executed_tools.append(tool_name)
        return {}

    monkeypatch.setattr(
        orchestrator,
        "execute_tool",
        fake_execute_tool,
    )

    client = FakeClient([
        make_response(
            output=[
                make_function_call(
                    name="list_pending_review_cases",
                    arguments="{invalid-json",
                )
            ]
        ),
        make_response(output_text="The tool arguments were invalid."),
    ])

    result = orchestrator.run_agent(
        "List pending cases.",
        client=client,
    )

    assert result["status"] == "completed"
    assert executed_tools == []

    assert result["tool_calls"] == [
        {
            "tool_name": "list_pending_review_cases",
            "status": "error",
        }
    ]

    tool_output = client.responses.requests[1]["input"][1]

    assert json.loads(tool_output["output"]) == {
        "status": "error",
        "message": (
            "The requested tool could not be executed "
            "with the supplied arguments."
        ),
    }


def test_agent_does_not_expose_tool_exception(monkeypatch):
    def fake_execute_tool(tool_name, arguments):
        raise RuntimeError(
            "Sensitive database connection information."
        )

    monkeypatch.setattr(
        orchestrator,
        "execute_tool",
        fake_execute_tool,
    )

    client = FakeClient([
        make_response(output=[make_function_call()]),
        make_response(output_text="The tool could not be executed."),
    ])

    result = orchestrator.run_agent(
        "Profile the patient data.",
        client=client,
    )

    tool_output = client.responses.requests[1]["input"][1]

    assert "Sensitive database connection information" not in (
        tool_output["output"]
    )

    assert result["tool_calls"][0]["status"] == "error"


def test_agent_stops_after_maximum_tool_iterations(monkeypatch):
    executed_tools = []

    def fake_execute_tool(tool_name, arguments):
        executed_tools.append(tool_name)
        return {"count": 10}

    monkeypatch.setattr(
        orchestrator,
        "execute_tool",
        fake_execute_tool,
    )

    client = FakeClient([
        make_response(output=[make_function_call()]),
        make_response(
            output=[
                make_function_call(
                    name="list_pending_review_cases",
                    arguments='{"limit": 10}',
                    call_id="call_test_456",
                )
            ]
        ),
    ])

    result = orchestrator.run_agent(
        "Profile the patient data.",
        client=client,
        max_tool_iterations=1,
    )

    assert result["status"] == "max_tool_iterations_reached"
    assert result["tool_rounds"] == 1

    # The first tool call was executed.
    # The second tool call was not executed.
    assert executed_tools == ["profile_patient_data"]

    assert len(client.responses.requests) == 2


@pytest.mark.parametrize(
    "user_message",
    ["", "   ", None, 123],
)
def test_agent_rejects_invalid_user_message(user_message):
    with pytest.raises(
        ValueError,
        match="user_message must be a nonempty string",
    ):
        orchestrator.run_agent(
            user_message,
            client=FakeClient([]),
        )


@pytest.mark.parametrize(
    "iteration_limit",
    [0, -1, 21, True, "5", 1.5],
)
def test_agent_rejects_invalid_iteration_limit(iteration_limit):
    with pytest.raises(
        ValueError,
        match="max_tool_iterations must be an integer",
    ):
        orchestrator.run_agent(
            "Test request",
            client=FakeClient([]),
            max_tool_iterations=iteration_limit,
        )


def test_agent_uses_configured_model_and_safety_instructions():
    client = FakeClient([
        make_response(output_text="Test completed.")
    ])

    orchestrator.run_agent(
        "Test request",
        client=client,
    )

    request = client.responses.requests[0]

    assert request["model"] == "test-model"
    assert request["instructions"] == orchestrator.AGENT_INSTRUCTIONS
    assert request["tool_choice"] == "auto"
    assert request["parallel_tool_calls"] is False
    assert request["tools"]


def test_agent_uses_configured_iteration_limit(monkeypatch):
    monkeypatch.setattr(
        orchestrator,
        "get_agent_settings",
        lambda: SimpleNamespace(
            model="test-model",
            max_tool_iterations=1,
        ),
    )

    client = FakeClient([
        make_response(output=[make_function_call()]),
        make_response(output_text="Completed."),
    ])

    monkeypatch.setattr(
        orchestrator,
        "execute_tool",
        lambda tool_name, arguments: {"count": 1},
    )

    result = orchestrator.run_agent(
        "Test request",
        client=client,
    )

    assert result["status"] == "completed"
    assert result["tool_rounds"] == 1
