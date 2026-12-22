"""Tests for the enterprise knowledge ingestion pipeline."""

from types import SimpleNamespace

import pytest

from backend.knowledge import ingest
from backend.knowledge.embeddings import EmbeddingSettings
from backend.knowledge.vector_store import VectorStoreSettings


def test_dry_run_loads_and_chunks_without_external_calls(
    monkeypatch,
):
    """Dry-run should stop before embedding or Pinecone access."""

    monkeypatch.setattr(
        ingest,
        "get_embedding_settings",
        lambda: pytest.fail(
            "Dry-run must not load embedding settings."
        ),
    )

    monkeypatch.setattr(
        ingest,
        "get_vector_store_settings",
        lambda: pytest.fail(
            "Dry-run must not load Pinecone settings."
        ),
    )

    monkeypatch.setattr(
        ingest,
        "connect_to_pinecone",
        lambda **kwargs: pytest.fail(
            "Dry-run must not connect to Pinecone."
        ),
    )

    monkeypatch.setattr(
        ingest,
        "embed_knowledge_chunks",
        lambda **kwargs: pytest.fail(
            "Dry-run must not generate embeddings."
        ),
    )

    monkeypatch.setattr(
        ingest,
        "upsert_embedded_chunks",
        lambda **kwargs: pytest.fail(
            "Dry-run must not upload vectors."
        ),
    )

    result = ingest.run_knowledge_ingestion(dry_run=True)

    assert result.document_count == 7
    assert result.chunk_count == 120
    assert result.vector_count == 0
    assert result.batch_count == 0
    assert result.namespace is None
    assert result.embedding_model is None
    assert result.dimensions is None
    assert result.dry_run is True


def test_ingestion_stops_when_dimensions_do_not_match(
    monkeypatch,
):
    """Dimension mismatch must be detected before external calls."""

    embedding_settings = EmbeddingSettings(
        model="text-embedding-3-small",
        dimensions=1536,
        batch_size=64,
    )

    vector_settings = VectorStoreSettings(
        api_key="test-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=1024,
        metric="cosine",
    )

    monkeypatch.setattr(
        ingest,
        "get_embedding_settings",
        lambda: embedding_settings,
    )

    monkeypatch.setattr(
        ingest,
        "get_vector_store_settings",
        lambda: vector_settings,
    )

    monkeypatch.setattr(
        ingest,
        "connect_to_pinecone",
        lambda **kwargs: pytest.fail(
            "Pinecone must not be contacted after a dimension mismatch."
        ),
    )

    monkeypatch.setattr(
        ingest,
        "embed_knowledge_chunks",
        lambda **kwargs: pytest.fail(
            "Embeddings must not be generated after a dimension mismatch."
        ),
    )

    with pytest.raises(
        ValueError,
        match="dimensions do not match",
    ):
        ingest.run_knowledge_ingestion()


def test_ingestion_runs_pipeline_in_expected_order(
    monkeypatch,
):
    """Validate the complete orchestration sequence."""

    events = []

    embedding_settings = EmbeddingSettings(
        model="text-embedding-3-small",
        dimensions=1536,
        batch_size=64,
    )

    vector_settings = VectorStoreSettings(
        api_key="test-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=1536,
        metric="cosine",
    )

    fake_connection = object()
    fake_embedded_chunks = [object(), object()]

    fake_upsert_result = SimpleNamespace(
        namespace="healthcare-mdm-policies",
        vector_count=120,
        batch_count=2,
    )

    monkeypatch.setattr(
        ingest,
        "get_embedding_settings",
        lambda: (
            events.append("embedding_settings")
            or embedding_settings
        ),
    )

    monkeypatch.setattr(
        ingest,
        "get_vector_store_settings",
        lambda: (
            events.append("vector_settings")
            or vector_settings
        ),
    )

    def fake_connect_to_pinecone(settings):
        events.append("connect")
        assert settings is vector_settings
        return fake_connection

    monkeypatch.setattr(
        ingest,
        "connect_to_pinecone",
        fake_connect_to_pinecone,
    )

    def fake_embed_knowledge_chunks(chunks, settings):
        events.append("embed")
        assert len(chunks) == 120
        assert settings is embedding_settings
        return fake_embedded_chunks

    monkeypatch.setattr(
        ingest,
        "embed_knowledge_chunks",
        fake_embed_knowledge_chunks,
    )

    def fake_upsert_embedded_chunks(
        connection,
        embedded_chunks,
    ):
        events.append("upsert")
        assert connection is fake_connection
        assert embedded_chunks is fake_embedded_chunks
        return fake_upsert_result

    monkeypatch.setattr(
        ingest,
        "upsert_embedded_chunks",
        fake_upsert_embedded_chunks,
    )

    result = ingest.run_knowledge_ingestion()

    assert events == [
        "embedding_settings",
        "vector_settings",
        "connect",
        "embed",
        "upsert",
    ]

    assert result.document_count == 7
    assert result.chunk_count == 120
    assert result.vector_count == 120
    assert result.batch_count == 2
    assert result.namespace == "healthcare-mdm-policies"
    assert result.embedding_model == "text-embedding-3-small"
    assert result.dimensions == 1536
    assert result.dry_run is False


def test_ingestion_does_not_embed_if_pinecone_connection_fails(
    monkeypatch,
):
    """Index validation must happen before paid embedding requests."""

    embedding_settings = EmbeddingSettings(
        model="text-embedding-3-small",
        dimensions=1536,
        batch_size=64,
    )

    vector_settings = VectorStoreSettings(
        api_key="test-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=1536,
        metric="cosine",
    )

    monkeypatch.setattr(
        ingest,
        "get_embedding_settings",
        lambda: embedding_settings,
    )

    monkeypatch.setattr(
        ingest,
        "get_vector_store_settings",
        lambda: vector_settings,
    )

    def fail_connection(settings):
        raise RuntimeError("Simulated Pinecone connection failure.")

    monkeypatch.setattr(
        ingest,
        "connect_to_pinecone",
        fail_connection,
    )

    monkeypatch.setattr(
        ingest,
        "embed_knowledge_chunks",
        lambda **kwargs: pytest.fail(
            "Embedding must not run when Pinecone validation fails."
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated Pinecone connection failure",
    ):
        ingest.run_knowledge_ingestion()
