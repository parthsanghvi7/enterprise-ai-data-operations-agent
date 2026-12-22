"""Tests for Pinecone vector-store configuration and connection."""

from types import SimpleNamespace

import pytest

import backend.knowledge.vector_store as vector_store
from backend.knowledge.vector_store import (
    PineconeConnectionError,
    PineconeIndexValidationError,
    VectorStoreConfigurationError,
    VectorStoreSettings,
    connect_to_pinecone,
    create_pinecone_client,
    get_vector_store_settings,
    validate_index_description,
)


@pytest.fixture
def settings():
    return VectorStoreSettings(
        api_key="test-api-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=1536,
        metric="cosine",
    )


@pytest.fixture
def valid_description():
    return SimpleNamespace(
        name="enterprise-knowledge",
        status=SimpleNamespace(ready=True),
        dimension=1536,
        metric="cosine",
    )


@pytest.fixture
def clean_environment(monkeypatch):
    monkeypatch.setattr(vector_store, "load_dotenv", lambda: None)

    for key in (
        "PINECONE_API_KEY",
        "PINECONE_INDEX_NAME",
        "PINECONE_NAMESPACE",
        "OPENAI_EMBEDDING_DIMENSIONS",
        "PINECONE_METRIC",
    ):
        monkeypatch.delenv(key, raising=False)


def test_default_settings(clean_environment, monkeypatch):
    monkeypatch.setenv("PINECONE_API_KEY", "test-api-key")

    result = get_vector_store_settings()

    assert result.api_key == "test-api-key"
    assert result.index_name == "enterprise-knowledge"
    assert result.namespace == "healthcare-mdm-policies"
    assert result.dimensions == 1536
    assert result.metric == "cosine"


def test_settings_read_environment_variables(clean_environment, monkeypatch):
    monkeypatch.setenv("PINECONE_API_KEY", "custom-key")
    monkeypatch.setenv("PINECONE_INDEX_NAME", "custom-index")
    monkeypatch.setenv("PINECONE_NAMESPACE", "custom-namespace")
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", "3072")
    monkeypatch.setenv("PINECONE_METRIC", "COSINE")

    result = get_vector_store_settings()

    assert result.api_key == "custom-key"
    assert result.index_name == "custom-index"
    assert result.namespace == "custom-namespace"
    assert result.dimensions == 3072
    assert result.metric == "cosine"


def test_missing_api_key_raises_error(clean_environment):
    with pytest.raises(
        VectorStoreConfigurationError,
        match="PINECONE_API_KEY",
    ):
        get_vector_store_settings()


@pytest.mark.parametrize(
    "variable",
    ["PINECONE_INDEX_NAME", "PINECONE_NAMESPACE"],
)
def test_empty_required_names_raise_error(
    clean_environment,
    monkeypatch,
    variable,
):
    monkeypatch.setenv("PINECONE_API_KEY", "test-api-key")
    monkeypatch.setenv(variable, "   ")

    with pytest.raises(VectorStoreConfigurationError):
        get_vector_store_settings()


@pytest.mark.parametrize("raw_dimensions", ["abc", "1.5", ""])
def test_invalid_dimensions_raise_error(
    clean_environment,
    monkeypatch,
    raw_dimensions,
):
    monkeypatch.setenv("PINECONE_API_KEY", "test-api-key")
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", raw_dimensions)

    with pytest.raises(
        VectorStoreConfigurationError,
        match="must be an integer",
    ):
        get_vector_store_settings()


@pytest.mark.parametrize("raw_dimensions", ["0", "-1536"])
def test_non_positive_dimensions_raise_error(
    clean_environment,
    monkeypatch,
    raw_dimensions,
):
    monkeypatch.setenv("PINECONE_API_KEY", "test-api-key")
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", raw_dimensions)

    with pytest.raises(
        VectorStoreConfigurationError,
        match="greater than zero",
    ):
        get_vector_store_settings()


def test_empty_metric_raises_error(clean_environment, monkeypatch):
    monkeypatch.setenv("PINECONE_API_KEY", "test-api-key")
    monkeypatch.setenv("PINECONE_METRIC", "   ")

    with pytest.raises(
        VectorStoreConfigurationError,
        match="PINECONE_METRIC",
    ):
        get_vector_store_settings()


def test_api_key_is_hidden_from_settings_repr(settings):
    assert "test-api-key" not in repr(settings)


def test_create_client_uses_injected_factory(settings):
    calls = []

    def fake_factory(**kwargs):
        calls.append(kwargs)
        return "fake-client"

    result = create_pinecone_client(
        settings=settings,
        client_factory=fake_factory,
    )

    assert result == "fake-client"
    assert calls == [{"api_key": "test-api-key"}]


def test_create_client_wraps_initialization_error(settings):
    def failing_factory(**kwargs):
        raise RuntimeError("connection failed")

    with pytest.raises(
        PineconeConnectionError,
        match="initialize the Pinecone client",
    ):
        create_pinecone_client(
            settings=settings,
            client_factory=failing_factory,
        )


def test_validate_accepts_compatible_index(settings, valid_description):
    result = validate_index_description(
        description=valid_description,
        settings=settings,
    )

    assert result is None


def test_validate_rejects_wrong_index_name(settings, valid_description):
    valid_description.name = "another-index"

    with pytest.raises(
        PineconeIndexValidationError,
        match="does not match",
    ):
        validate_index_description(valid_description, settings)


@pytest.mark.parametrize("ready", [False, None])
def test_validate_rejects_index_that_is_not_ready(
    settings,
    valid_description,
    ready,
):
    valid_description.status.ready = ready

    with pytest.raises(
        PineconeIndexValidationError,
        match="not ready",
    ):
        validate_index_description(valid_description, settings)


def test_validate_rejects_wrong_dimensions(settings, valid_description):
    valid_description.dimension = 768

    with pytest.raises(
        PineconeIndexValidationError,
        match="dimension is 768",
    ):
        validate_index_description(valid_description, settings)


def test_validate_rejects_missing_metric(settings, valid_description):
    valid_description.metric = None

    with pytest.raises(
        PineconeIndexValidationError,
        match="Could not determine",
    ):
        validate_index_description(valid_description, settings)


def test_validate_rejects_wrong_metric(settings, valid_description):
    valid_description.metric = "euclidean"

    with pytest.raises(
        PineconeIndexValidationError,
        match="metric is 'euclidean'",
    ):
        validate_index_description(valid_description, settings)


def test_connect_returns_validated_connection(settings, valid_description):
    fake_index = object()
    calls = []

    class FakeIndexes:
        def describe(self, name):
            calls.append(("describe", name))
            return valid_description

    class FakeClient:
        indexes = FakeIndexes()

        def index(self, name):
            calls.append(("index", name))
            return fake_index

    fake_client = FakeClient()

    def fake_factory(**kwargs):
        calls.append(("client", kwargs))
        return fake_client

    result = connect_to_pinecone(
        settings=settings,
        client_factory=fake_factory,
    )

    assert result.client is fake_client
    assert result.index is fake_index
    assert result.index_description is valid_description
    assert result.settings == settings

    assert calls == [
        ("client", {"api_key": "test-api-key"}),
        ("describe", "enterprise-knowledge"),
        ("index", "enterprise-knowledge"),
    ]


def test_connect_wraps_index_description_error(settings):
    class FakeIndexes:
        def describe(self, name):
            raise RuntimeError("API unavailable")

    class FakeClient:
        indexes = FakeIndexes()

    with pytest.raises(
        PineconeConnectionError,
        match="Could not describe Pinecone index",
    ):
        connect_to_pinecone(
            settings=settings,
            client_factory=lambda **kwargs: FakeClient(),
        )


def test_connect_stops_before_index_client_if_validation_fails(
    settings,
    valid_description,
):
    valid_description.dimension = 768

    class FakeIndexes:
        def describe(self, name):
            return valid_description

    class FakeClient:
        indexes = FakeIndexes()

        def index(self, name):
            pytest.fail("Index client must not be initialized after validation failure.")

    with pytest.raises(PineconeIndexValidationError):
        connect_to_pinecone(
            settings=settings,
            client_factory=lambda **kwargs: FakeClient(),
        )


def test_connect_wraps_index_client_initialization_error(
    settings,
    valid_description,
):
    class FakeIndexes:
        def describe(self, name):
            return valid_description

    class FakeClient:
        indexes = FakeIndexes()

        def index(self, name):
            raise RuntimeError("data plane unavailable")

    with pytest.raises(
        PineconeConnectionError,
        match="Could not initialize the data-plane client",
    ):
        connect_to_pinecone(
            settings=settings,
            client_factory=lambda **kwargs: FakeClient(),
        )
