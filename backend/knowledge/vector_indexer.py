"""Pinecone document creation and adaptive batch upsert for enterprise knowledge."""

import json
import math
from dataclasses import dataclass

from backend.knowledge.embeddings import EmbeddedKnowledgeChunk
from backend.knowledge.vector_store import PineconeConnection


DEFAULT_PINECONE_UPSERT_BATCH_SIZE = 50
DEFAULT_PINECONE_MAX_CONCURRENCY = 1
MAX_PINECONE_METADATA_BYTES = 40 * 1024


class VectorUpsertError(RuntimeError):
    """Raised when document validation or Pinecone upsert fails."""


@dataclass(frozen=True)
class VectorUpsertResult:
    """Summary of a completed Pinecone document upsert."""

    namespace: str
    vector_count: int
    batch_count: int
    vector_ids: tuple[str, ...]


def _validate_metadata(metadata: dict, chunk_id: str) -> None:
    """Validate metadata against supported Pinecone document values."""

    if not isinstance(metadata, dict):
        raise VectorUpsertError(
            f"Metadata for chunk {chunk_id!r} must be a dictionary."
        )

    for key, value in metadata.items():
        if not isinstance(key, str) or not key.strip():
            raise VectorUpsertError(
                f"Chunk {chunk_id!r} contains an invalid metadata key."
            )

        if isinstance(value, (str, bool, int)):
            continue

        if isinstance(value, float):
            if not math.isfinite(value):
                raise VectorUpsertError(
                    f"Metadata field {key!r} for chunk {chunk_id!r} "
                    "contains a non-finite number."
                )
            continue

        if isinstance(value, list) and all(
            isinstance(item, str) for item in value
        ):
            continue

        raise VectorUpsertError(
            f"Metadata field {key!r} for chunk {chunk_id!r} "
            "has an unsupported value type."
        )

    try:
        metadata_size = len(
            json.dumps(
                metadata,
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        )
    except (TypeError, ValueError) as error:
        raise VectorUpsertError(
            f"Metadata for chunk {chunk_id!r} is not JSON-compatible."
        ) from error

    if metadata_size > MAX_PINECONE_METADATA_BYTES:
        raise VectorUpsertError(
            f"Metadata for chunk {chunk_id!r} exceeds Pinecone's "
            "40 KB metadata limit."
        )


def _build_vector_record(
    embedded_chunk: EmbeddedKnowledgeChunk,
    expected_dimensions: int,
) -> dict:
    """
    Convert an embedded chunk into a Pinecone Documents API record.

    The index schema defines chunk_text as the dense-vector field.
    The embedding is stored in chunk_text; remaining fields are document
    metadata and searchable content.
    """

    chunk_id = embedded_chunk.chunk_id

    if not isinstance(chunk_id, str) or not chunk_id.strip():
        raise VectorUpsertError(
            "Every embedded knowledge chunk must have a non-empty ID."
        )

    embedding = embedded_chunk.embedding

    if not isinstance(embedding, (list, tuple)):
        raise VectorUpsertError(
            f"Embedding for chunk {chunk_id!r} must be a list or tuple."
        )

    if len(embedding) != expected_dimensions:
        raise VectorUpsertError(
            f"Chunk {chunk_id!r} has {len(embedding)} embedding dimensions; "
            f"expected {expected_dimensions}."
        )

    validated_values = []

    for value in embedding:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise VectorUpsertError(
                f"Embedding for chunk {chunk_id!r} "
                "contains an invalid numeric value."
            )

        validated_values.append(float(value))

    metadata = dict(embedded_chunk.metadata)
    _validate_metadata(metadata, chunk_id)

    # Keep the deterministic chunk ID available as a document field.
    metadata["chunk_id"] = chunk_id

    # Pinecone Documents API format:
    # _id        = deterministic document identifier
    # chunk_text = dense-vector field defined by the index schema
    # other keys = metadata and searchable document content
    return {
        "_id": chunk_id,
        "chunk_text": validated_values,
        **metadata,
    }


def build_vector_records(
    embedded_chunks: list[EmbeddedKnowledgeChunk],
    expected_dimensions: int,
) -> list[dict]:
    """
    Validate embedded chunks and build Pinecone document records.

    All records are validated before any remote upsert is attempted.
    """

    if not isinstance(embedded_chunks, list):
        raise VectorUpsertError(
            "Embedded chunks must be provided as a list."
        )

    if (
        isinstance(expected_dimensions, bool)
        or not isinstance(expected_dimensions, int)
        or expected_dimensions <= 0
    ):
        raise VectorUpsertError(
            "Expected embedding dimensions must be a positive integer."
        )

    records = []
    discovered_ids = set()

    for index, embedded_chunk in enumerate(embedded_chunks):
        if not isinstance(embedded_chunk, EmbeddedKnowledgeChunk):
            raise VectorUpsertError(
                f"Input at position {index} is not an "
                "EmbeddedKnowledgeChunk."
            )

        record = _build_vector_record(
            embedded_chunk=embedded_chunk,
            expected_dimensions=expected_dimensions,
        )

        if record["_id"] in discovered_ids:
            raise VectorUpsertError(
                f"Duplicate vector ID discovered: {record['_id']!r}."
            )

        discovered_ids.add(record["_id"])
        records.append(record)

    return records


def _result_value(result, field: str, default=None):
    """Read a result field from either an SDK object or dictionary."""

    if isinstance(result, dict):
        return result.get(field, default)

    return getattr(result, field, default)


def _format_batch_errors(errors) -> str:
    """Build a concise description of Pinecone's reported batch failures."""

    descriptions = []

    for error in errors or []:
        if isinstance(error, dict):
            message = error.get("error_message", "Unspecified batch failure")
            retryable = error.get("retryable", "unknown")
            batch_index = error.get("batch_index", "unknown")
        else:
            message = getattr(
                error,
                "error_message",
                "Unspecified batch failure",
            )
            retryable = getattr(error, "retryable", "unknown")
            batch_index = getattr(error, "batch_index", "unknown")

        descriptions.append(
            f"batch {batch_index}: {message} (retryable={retryable})"
        )

    return "; ".join(descriptions) or "Pinecone reported an unspecified failure."


def upsert_embedded_chunks(
    connection: PineconeConnection,
    embedded_chunks: list[EmbeddedKnowledgeChunk],
    batch_size: int = DEFAULT_PINECONE_UPSERT_BATCH_SIZE,
    max_concurrency: int = DEFAULT_PINECONE_MAX_CONCURRENCY,
) -> VectorUpsertResult:
    """
    Insert or update embedded knowledge documents in the configured
    Pinecone namespace using the Documents API's adaptive batch upsert.

    Pinecone's SDK handles batching and recursively splits requests
    rejected for excessive payload size.

    All records are validated before the first remote request.
    """

    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or batch_size <= 0
    ):
        raise VectorUpsertError(
            "Batch size must be a positive integer."
        )

    if (
        isinstance(max_concurrency, bool)
        or not isinstance(max_concurrency, int)
        or max_concurrency <= 0
    ):
        raise VectorUpsertError(
            "Maximum concurrency must be a positive integer."
        )

    if not isinstance(connection, PineconeConnection):
        raise VectorUpsertError(
            "A validated PineconeConnection is required."
        )

    settings = connection.settings

    records = build_vector_records(
        embedded_chunks=embedded_chunks,
        expected_dimensions=settings.dimensions,
    )

    if not records:
        return VectorUpsertResult(
            namespace=settings.namespace,
            vector_count=0,
            batch_count=0,
            vector_ids=(),
        )

    try:
        response = connection.index.documents.batch_upsert(
            namespace=settings.namespace,
            documents=records,
            batch_size=batch_size,
            max_concurrency=max_concurrency,
            show_progress=False,
        )
    except Exception as error:
        raise VectorUpsertError(
            "Pinecone document batch upsert failed before a result "
            "could be verified. Some documents may already have been "
            "written. Rerunning is safe because document IDs are "
            "deterministic."
        ) from error

    successful_count = _result_value(
        response,
        "successful_item_count",
    )
    total_batch_count = _result_value(
        response,
        "total_batch_count",
        0,
    )
    errors = _result_value(response, "errors", []) or []
    failed_count = _result_value(response, "failed_item_count", 0)
    has_errors = _result_value(response, "has_errors", bool(errors))

    if (
        isinstance(successful_count, bool)
        or not isinstance(successful_count, int)
        or successful_count < 0
    ):
        raise VectorUpsertError(
            "Pinecone returned an invalid successful document count. "
            "Inspect the namespace before retrying."
        )

    if (
        isinstance(total_batch_count, bool)
        or not isinstance(total_batch_count, int)
        or total_batch_count < 0
    ):
        raise VectorUpsertError(
            "Pinecone returned an invalid batch count. "
            "Inspect the namespace before retrying."
        )

    if has_errors or failed_count or successful_count != len(records):
        failure_details = _format_batch_errors(errors)

        raise VectorUpsertError(
            "Pinecone document batch upsert was incomplete: "
            f"{successful_count}/{len(records)} documents reported "
            f"successful; {failed_count} reported failed. "
            f"Details: {failure_details} "
            "Inspect the namespace before retrying. Deterministic "
            "document IDs make a corrected retry idempotent."
        )

    return VectorUpsertResult(
        namespace=settings.namespace,
        vector_count=successful_count,
        batch_count=total_batch_count,
        vector_ids=tuple(record["_id"] for record in records),
    )
