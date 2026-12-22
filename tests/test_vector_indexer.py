
"""Tests for Pinecone document record creation and adaptive batch upsert."""

from types import SimpleNamespace

import pytest

from backend.knowledge.embeddings import EmbeddedKnowledgeChunk
from backend.knowledge.vector_indexer import (
    VectorUpsertError,
    build_vector_records,
    upsert_embedded_chunks,
)
from backend.knowledge.vector_store import (
    PineconeConnection,
    VectorStoreSettings,
)


def make_embedded_chunk(
    chunk_id="POL-001-chunk-0000",
    embedding=(0.1, 0.2, 0.3),
    metadata=None,
):
    """Create a representative embedded knowledge chunk."""

    return EmbeddedKnowledgeChunk(
        chunk_id=chunk_id,
        embedding=embedding,
        metadata=metadata or {
            "document_id": "POL-001",
            "document_title": "Data Quality Standards",
            "document_type": "POLICY",
            "source_filename": "POL-001_data_quality_standards.md",
            "section_path": "Data Quality",
            "section_paths": ["Data Quality", "Validation"],
            "chunk_index": 0,
            "content": "Patient data must be accurate and complete.",
        },
    )


class FakeDocumentsAPI:
    """Capture Documents API batch-upsert requests without network access."""

    def __init__(self, result=None, exception=None):
        self.calls = []
        self.result = result
        self.exception = exception

    def batch_upsert(
        self,
        namespace,
        documents,
        batch_size,
        max_concurrency,
        show_progress,
    ):
        self.calls.append({
            "namespace": namespace,
            "documents": documents,
            "batch_size": batch_size,
            "max_concurrency": max_concurrency,
            "show_progress": show_progress,
        })

        if self.exception is not None:
            raise self.exception

        if self.result is not None:
            return self.result

        # Default simulated successful SDK BatchResult.
        return SimpleNamespace(
            successful_item_count=len(documents),
            failed_item_count=0,
            total_batch_count=(
                len(documents) + batch_size - 1
            ) // batch_size,
            errors=[],
            has_errors=False,
        )


class FakePineconeIndex:
    """Expose the Documents API batch_upsert interface."""

    def __init__(self, result=None, exception=None):
        self.documents = FakeDocumentsAPI(
            result=result,
            exception=exception,
        )


def make_connection(fake_index=None):
    """Create a validated connection using a fake data-plane index."""

    settings = VectorStoreSettings(
        api_key="test-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=3,
        metric="cosine",
    )

    return PineconeConnection(
        client=object(),
        index=fake_index or FakePineconeIndex(),
        index_description=object(),
        settings=settings,
    )


def test_build_vector_records_uses_documents_api_schema():
    chunk = make_embedded_chunk()

    records = build_vector_records(
        embedded_chunks=[chunk],
        expected_dimensions=3,
    )

    assert len(records) == 1

    record = records[0]

    assert record["_id"] == "POL-001-chunk-0000"
    assert record["chunk_text"] == [0.1, 0.2, 0.3]

    assert record["document_id"] == "POL-001"
    assert record["document_title"] == "Data Quality Standards"
    assert record["document_type"] == "POLICY"
    assert record["source_filename"] == (
        "POL-001_data_quality_standards.md"
    )
    assert record["section_path"] == "Data Quality"
    assert record["section_paths"] == [
        "Data Quality",
        "Validation",
    ]
    assert record["chunk_index"] == 0
    assert record["content"] == (
        "Patient data must be accurate and complete."
    )
    assert record["chunk_id"] == "POL-001-chunk-0000"

    assert "id" not in record
    assert "values" not in record
    assert "metadata" not in record


def test_build_vector_records_rejects_wrong_dimensions():
    chunk = make_embedded_chunk(embedding=(0.1, 0.2))

    with pytest.raises(VectorUpsertError, match="dimensions"):
        build_vector_records([chunk], expected_dimensions=3)


@pytest.mark.parametrize(
    "embedding",
    [
        (0.1, float("nan"), 0.3),
        (0.1, float("inf"), 0.3),
        (0.1, True, 0.3),
        (0.1, "0.2", 0.3),
    ],
)
def test_build_vector_records_rejects_invalid_embedding_values(
    embedding,
):
    chunk = make_embedded_chunk(embedding=embedding)

    with pytest.raises(VectorUpsertError, match="invalid numeric"):
        build_vector_records([chunk], expected_dimensions=3)


def test_build_vector_records_rejects_duplicate_ids():
    first = make_embedded_chunk()
    second = make_embedded_chunk()

    with pytest.raises(VectorUpsertError, match="Duplicate vector ID"):
        build_vector_records(
            [first, second],
            expected_dimensions=3,
        )


def test_build_vector_records_rejects_unsupported_metadata():
    chunk = make_embedded_chunk(
        metadata={"unsupported": {"nested": "value"}}
    )

    with pytest.raises(VectorUpsertError, match="unsupported value type"):
        build_vector_records([chunk], expected_dimensions=3)


def test_upsert_embedded_chunks_uses_adaptive_documents_batch_api():
    fake_index = FakePineconeIndex()
    connection = make_connection(fake_index)
    chunks = [make_embedded_chunk()]

    result = upsert_embedded_chunks(
        connection=connection,
        embedded_chunks=chunks,
    )

    assert result.namespace == "healthcare-mdm-policies"
    assert result.vector_count == 1
    assert result.batch_count == 1
    assert result.vector_ids == ("POL-001-chunk-0000",)

    calls = fake_index.documents.calls

    assert len(calls) == 1
    assert calls[0]["namespace"] == "healthcare-mdm-policies"
    assert calls[0]["documents"][0]["_id"] == (
        "POL-001-chunk-0000"
    )
    assert calls[0]["batch_size"] == 50
    assert calls[0]["max_concurrency"] == 1
    assert calls[0]["show_progress"] is False


def test_upsert_embedded_chunks_passes_batch_configuration():
    fake_index = FakePineconeIndex()
    connection = make_connection(fake_index)

    chunks = [
        make_embedded_chunk(
            chunk_id=f"POL-001-chunk-{index:04d}"
        )
        for index in range(5)
    ]

    result = upsert_embedded_chunks(
        connection=connection,
        embedded_chunks=chunks,
        batch_size=2,
        max_concurrency=3,
    )

    assert result.vector_count == 5
    assert result.batch_count == 3

    assert len(fake_index.documents.calls) == 1

    call = fake_index.documents.calls[0]
    assert len(call["documents"]) == 5
    assert call["batch_size"] == 2
    assert call["max_concurrency"] == 3


def test_upsert_embedded_chunks_does_not_call_pinecone_for_empty_input():
    fake_index = FakePineconeIndex()
    connection = make_connection(fake_index)

    result = upsert_embedded_chunks(
        connection=connection,
        embedded_chunks=[],
    )

    assert result.vector_count == 0
    assert result.batch_count == 0
    assert result.vector_ids == ()
    assert fake_index.documents.calls == []


def test_upsert_validates_all_records_before_first_remote_call():
    fake_index = FakePineconeIndex()
    connection = make_connection(fake_index)

    valid_chunk = make_embedded_chunk(
        chunk_id="POL-001-chunk-0000"
    )
    invalid_chunk = make_embedded_chunk(
        chunk_id="POL-001-chunk-0001",
        embedding=(0.1, 0.2),
    )

    with pytest.raises(VectorUpsertError, match="dimensions"):
        upsert_embedded_chunks(
            connection=connection,
            embedded_chunks=[valid_chunk, invalid_chunk],
        )

    assert fake_index.documents.calls == []


def test_upsert_reports_partial_failure():
    failed_error = SimpleNamespace(
        batch_index=1,
        retryable=False,
        error_message="Simulated invalid document",
        items=[{"_id": "POL-001-chunk-0002"}],
    )

    fake_result = SimpleNamespace(
        successful_item_count=2,
        failed_item_count=1,
        total_batch_count=2,
        errors=[failed_error],
        has_errors=True,
    )

    fake_index = FakePineconeIndex(result=fake_result)
    connection = make_connection(fake_index)

    chunks = [
        make_embedded_chunk(
            chunk_id=f"POL-001-chunk-{index:04d}"
        )
        for index in range(3)
    ]

    with pytest.raises(
        VectorUpsertError,
        match="2/3 documents reported successful",
    ):
        upsert_embedded_chunks(
            connection=connection,
            embedded_chunks=chunks,
            batch_size=2,
        )

    assert len(fake_index.documents.calls) == 1


def test_upsert_reports_unexpected_successful_count():
    fake_result = SimpleNamespace(
        successful_item_count=0,
        failed_item_count=0,
        total_batch_count=1,
        errors=[],
        has_errors=False,
    )

    fake_index = FakePineconeIndex(result=fake_result)
    connection = make_connection(fake_index)

    with pytest.raises(
        VectorUpsertError,
        match="incomplete",
    ):
        upsert_embedded_chunks(
            connection=connection,
            embedded_chunks=[make_embedded_chunk()],
        )


def test_upsert_wraps_unexpected_sdk_exception():
    fake_index = FakePineconeIndex(
        exception=RuntimeError("Simulated network failure")
    )
    connection = make_connection(fake_index)

    with pytest.raises(
        VectorUpsertError,
        match="may already have been written",
    ):
        upsert_embedded_chunks(
            connection=connection,
            embedded_chunks=[make_embedded_chunk()],
        )


@pytest.mark.parametrize(
    "batch_size,max_concurrency",
    [
        (0, 1),
        (-1, 1),
        (True, 1),
        (1, 0),
        (1, -1),
        (1, True),
    ],
)
def test_upsert_rejects_invalid_batch_configuration(
    batch_size,
    max_concurrency,
):
    fake_index = FakePineconeIndex()
    connection = make_connection(fake_index)

    with pytest.raises(VectorUpsertError):
        upsert_embedded_chunks(
            connection=connection,
            embedded_chunks=[make_embedded_chunk()],
            batch_size=batch_size,
            max_concurrency=max_concurrency,
        )

    assert fake_index.documents.calls == []
