import pytest

import backend.tools.registry as registry


def test_registry_contains_expected_tools():
    assert set(registry.TOOL_REGISTRY) == {
        "profile_patient_data",
        "list_pending_review_cases",
        "investigate_review_case",
    }


def test_get_tool_definitions_excludes_python_functions():
    definitions = registry.get_tool_definitions()

    assert len(definitions) == 3

    for definition in definitions:
        assert "name" in definition
        assert "description" in definition
        assert "parameters" in definition
        assert "function" not in definition


def test_profile_tool_has_no_arguments():
    tool = registry.TOOL_REGISTRY["profile_patient_data"]

    assert tool["parameters"]["properties"] == {}
    assert tool["parameters"]["required"] == []
    assert tool["parameters"]["additionalProperties"] is False


def test_review_queue_tool_requires_limit():
    tool = registry.TOOL_REGISTRY["list_pending_review_cases"]

    assert set(tool["parameters"]["properties"]) == {"limit"}
    assert tool["parameters"]["required"] == ["limit"]
    assert tool["parameters"]["additionalProperties"] is False


def test_execute_tool_calls_registered_function(monkeypatch):
    expected_result = {
        "data_quality": {"total_records": 100},
        "duplicate_contacts": {"phone": {}, "email": {}},
    }

    def fake_profile_patient_data():
        return expected_result

    monkeypatch.setattr(
        registry,
        "TOOL_REGISTRY",
        {
            "profile_patient_data": {
                "description": "Test tool",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
                "function": fake_profile_patient_data,
            }
        },
    )

    result = registry.execute_tool(
        "profile_patient_data",
        {},
    )

    assert result == expected_result


def test_execute_tool_passes_arguments_to_function(monkeypatch):
    received_arguments = {}

    def fake_list_pending_review_cases(limit):
        received_arguments["limit"] = limit
        return {"count": 0, "cases": []}

    monkeypatch.setattr(
        registry,
        "TOOL_REGISTRY",
        {
            "list_pending_review_cases": {
                "description": "Test tool",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer"},
                    },
                    "required": ["limit"],
                    "additionalProperties": False,
                },
                "function": fake_list_pending_review_cases,
            }
        },
    )

    result = registry.execute_tool(
        "list_pending_review_cases",
        {"limit": 25},
    )

    assert received_arguments == {"limit": 25}
    assert result == {"count": 0, "cases": []}


def test_execute_tool_rejects_unknown_tool():
    with pytest.raises(ValueError, match="Unknown tool"):
        registry.execute_tool("execute_arbitrary_sql", {})


def test_execute_tool_rejects_non_dictionary_arguments():
    with pytest.raises(
        ValueError,
        match="Tool arguments must be a dictionary",
    ):
        registry.execute_tool("profile_patient_data", "invalid")


def test_execute_tool_rejects_unexpected_arguments():
    with pytest.raises(
        ValueError,
        match="Unexpected tool arguments",
    ):
        registry.execute_tool(
            "profile_patient_data",
            {"sql": "SELECT * FROM patient_records"},
        )


def test_execute_tool_rejects_missing_required_arguments():
    with pytest.raises(
        ValueError,
        match="Missing required tool arguments",
    ):
        registry.execute_tool(
            "list_pending_review_cases",
            {},
        )



def test_get_openai_tool_definitions_uses_responses_api_format():
    definitions = registry.get_openai_tool_definitions()

    assert len(definitions) == 3

    for definition in definitions:
        assert definition["type"] == "function"
        assert definition["strict"] is True
        assert "name" in definition
        assert "description" in definition
        assert "parameters" in definition


def test_openai_tool_definitions_use_strict_compatible_schemas():
    definitions = registry.get_openai_tool_definitions()

    for definition in definitions:
        schema = definition["parameters"]

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False

        assert set(schema["properties"]) == set(schema["required"])

def test_investigation_tool_requires_review_case_id_and_question():
    tool = registry.TOOL_REGISTRY["investigate_review_case"]

    assert set(tool["parameters"]["properties"]) == {
        "review_case_id",
        "question",
    }
    assert tool["parameters"]["required"] == [
        "review_case_id",
        "question",
    ]
    assert tool["parameters"]["additionalProperties"] is False