import pytest

@pytest.fixture(autouse=True)
def disable_dotenv_loading(monkeypatch):
    monkeypatch.setattr(
        "backend.agent.config.load_dotenv",
        lambda: False,
    )

from backend.agent.config import (
    DEFAULT_MAX_TOOL_ITERATIONS,
    DEFAULT_MODEL,
    get_agent_settings,
)


def test_agent_settings_use_defaults(monkeypatch):
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("AGENT_MAX_TOOL_ITERATIONS", raising=False)

    settings = get_agent_settings()

    assert settings.model == DEFAULT_MODEL
    assert settings.max_tool_iterations == DEFAULT_MAX_TOOL_ITERATIONS


def test_agent_settings_read_environment_variables(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setenv("AGENT_MAX_TOOL_ITERATIONS", "8")

    settings = get_agent_settings()

    assert settings.model == "test-model"
    assert settings.max_tool_iterations == 8


def test_agent_settings_reject_empty_model(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "   ")

    with pytest.raises(ValueError, match="OPENAI_MODEL cannot be empty"):
        get_agent_settings()


@pytest.mark.parametrize("value", ["abc", "1.5", ""])
def test_agent_settings_reject_non_integer_iteration_limit(
    monkeypatch,
    value,
):
    monkeypatch.setenv("AGENT_MAX_TOOL_ITERATIONS", value)

    with pytest.raises(
        ValueError,
        match="AGENT_MAX_TOOL_ITERATIONS must be an integer",
    ):
        get_agent_settings()


@pytest.mark.parametrize("value", ["0", "-1", "21"])
def test_agent_settings_reject_out_of_range_iteration_limit(
    monkeypatch,
    value,
):
    monkeypatch.setenv("AGENT_MAX_TOOL_ITERATIONS", value)

    with pytest.raises(
        ValueError,
        match="AGENT_MAX_TOOL_ITERATIONS must be between 1 and 20",
    ):
        get_agent_settings()


def test_agent_settings_are_immutable():
    settings = get_agent_settings()

    with pytest.raises(AttributeError):
        settings.model = "another-model"
