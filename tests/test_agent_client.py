import pytest

@pytest.fixture(autouse=True)
def disable_dotenv_loading(monkeypatch):
    monkeypatch.setattr(
        "backend.agent.client.load_dotenv",
        lambda: False,
    )

import backend.agent.client as agent_client


def test_create_openai_client_uses_explicit_api_key(monkeypatch):
    captured = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            captured["api_key"] = api_key

    monkeypatch.setattr(agent_client, "OpenAI", FakeOpenAI)

    client = agent_client.create_openai_client(
        api_key="test-api-key"
    )

    assert isinstance(client, FakeOpenAI)
    assert captured["api_key"] == "test-api-key"


def test_create_openai_client_reads_environment_variable(monkeypatch):
    captured = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            captured["api_key"] = api_key

    monkeypatch.setattr(agent_client, "OpenAI", FakeOpenAI)
    monkeypatch.setenv("OPENAI_API_KEY", "environment-test-key")

    client = agent_client.create_openai_client()

    assert isinstance(client, FakeOpenAI)
    assert captured["api_key"] == "environment-test-key"


def test_create_openai_client_rejects_missing_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(
        RuntimeError,
        match="OPENAI_API_KEY is missing",
    ):
        agent_client.create_openai_client()


@pytest.mark.parametrize("api_key", ["", "   "])
def test_create_openai_client_rejects_empty_explicit_key(
    monkeypatch,
    api_key,
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(
        RuntimeError,
        match="OPENAI_API_KEY is missing",
    ):
        agent_client.create_openai_client(api_key=api_key)


def test_create_openai_client_strips_api_key(monkeypatch):
    captured = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            captured["api_key"] = api_key

    monkeypatch.setattr(agent_client, "OpenAI", FakeOpenAI)

    agent_client.create_openai_client(
        api_key="  test-api-key  "
    )

    assert captured["api_key"] == "test-api-key"
