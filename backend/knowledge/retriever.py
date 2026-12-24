"""Semantic retrieval of healthcare MDM governance knowledge from Pinecone."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pinecone.models.documents.score_by import DenseVectorQuery

from backend.knowledge.embeddings import (
    EmbeddingSettings,
    embed_texts,
    get_embedding_settings,
)
from backend.knowledge.vector_store import (
    PineconeConnection,
    VectorStoreSettings,
    connect_to_pinecone,
    get_vector_store_settings,
)


DEFAULT_RETRIEVAL_TOP_K = 5
MAX_RETRIEVAL_TOP_K = 100

DEFAULT_INCLUDE_FIELDS = [
    "content",
    "document_id",
    "document_title",
    "document_type",
    "source_filename",
    "section_path",
    "section_paths",
    "chunk_index",
]


class KnowledgeRetrievalError(Exception):
    """Raised when knowledge retrieval cannot be completed."""


class KnowledgeRetrievalConfigurationError(KnowledgeRetrievalError):
    """Raised when retrieval configuration is invalid."""


@dataclass(frozen=True)
class RetrievedKnowledgeChunk:
    """A policy chunk returned by semantic retrieval."""

    chunk_id: str
    score: float
    content: str
    document_id: str | None
    document_title: str | None
    document_type: str | None
    source_filename: str | None
    section_path: str | None
    section_paths: tuple[str, ...]
    chunk_index: int | None


@dataclass(frozen=True)
class KnowledgeRetrievalResponse:
    """Structured response containing ranked knowledge chunks."""

    query: str
    namespace: str
    matches: tuple[RetrievedKnowledgeChunk, ...]


def _validate_query(query: str) -> str:
    """Validate and normalize the user's retrieval question."""

    if not isinstance(query, str):
        raise KnowledgeRetrievalConfigurationError(
            "The retrieval query must be a string."
        )

    normalized_query = query.strip()

    if not normalized_query:
        raise KnowledgeRetrievalConfigurationError(
            "The retrieval query cannot be empty."
        )

    return normalized_query


def _validate_top_k(top_k: int) -> None:
    """Validate the requested number of retrieval results."""

    if isinstance(top_k, bool) or not isinstance(top_k, int):
        raise KnowledgeRetrievalConfigurationError(
            "top_k must be an integer."
        )

    if not 1 <= top_k <= MAX_RETRIEVAL_TOP_K:
        raise KnowledgeRetrievalConfigurationError(
            f"top_k must be between 1 and {MAX_RETRIEVAL_TOP_K}."
        )


def _validate_metadata_filter(
    metadata_filter: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """Validate the optional Pinecone metadata filter."""

    if metadata_filter is None:
        return None

    if not isinstance(metadata_filter, Mapping):
        raise KnowledgeRetrievalConfigurationError(
            "metadata_filter must be a mapping or None."
        )

    if not metadata_filter:
        return None

    return dict(metadata_filter)


def _validate_query_embedding(
    embedding: Any,
    expected_dimensions: int,
) -> list[float]:
    """Validate the generated query embedding before searching Pinecone."""

    if not isinstance(embedding, (list, tuple)):
        raise KnowledgeRetrievalError(
            "The query embedding must be a list or tuple."
        )

    if len(embedding) != expected_dimensions:
        raise KnowledgeRetrievalError(
            "Query embedding dimension mismatch: "
            f"expected {expected_dimensions}, received {len(embedding)}."
        )

    validated_values: list[float] = []

    for position, value in enumerate(embedding):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise KnowledgeRetrievalError(
                f"Invalid query embedding value at position {position}."
            )

        numeric_value = float(value)

        if not math.isfinite(numeric_value):
            raise KnowledgeRetrievalError(
                f"Non-finite query embedding value at position {position}."
            )

        validated_values.append(numeric_value)

    return validated_values


def _read_document_field(document: Any, field: str) -> Any:
    """Read a field from a Pinecone Document or compatible mapping."""

    # Dictionaries and other mappings store fields as key-value pairs.
    if isinstance(document, Mapping):
        return document.get(field)

    # Pinecone Document exposes its identifier through the .id attribute.
    # Check object attributes before calling .get().
    attribute_value = getattr(document, field, None)

    if attribute_value is not None:
        return attribute_value

    # Other document fields, such as content and metadata, are accessed
    # through Pinecone Document's .get() method.
    getter = getattr(document, "get", None)

    if callable(getter):
        return getter(field)

    return None


def _optional_string(value: Any) -> str | None:
    """Return a non-empty string or None."""

    if value is None:
        return None

    if not isinstance(value, str):
        raise KnowledgeRetrievalError(
            "A returned document metadata field was not a string."
        )

    return value or None


def _build_retrieved_chunk(document: Any) -> RetrievedKnowledgeChunk:
    """Convert a Pinecone search result into our application data model."""

    chunk_id = _read_document_field(document, "id")

    if chunk_id is None:
        chunk_id = _read_document_field(document, "_id")

    if not isinstance(chunk_id, str) or not chunk_id.strip():
        raise KnowledgeRetrievalError(
            "A Pinecone search result is missing its document ID."
        )

    score = _read_document_field(document, "score")

    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise KnowledgeRetrievalError(
            f"Search result {chunk_id} has an invalid relevance score."
        )

    score = float(score)

    if not math.isfinite(score):
        raise KnowledgeRetrievalError(
            f"Search result {chunk_id} has a non-finite relevance score."
        )

    content = _read_document_field(document, "content")

    if not isinstance(content, str) or not content.strip():
        raise KnowledgeRetrievalError(
            f"Search result {chunk_id} is missing its chunk content."
        )

    section_paths_value = _read_document_field(document, "section_paths")

    if section_paths_value is None:
        section_paths: tuple[str, ...] = ()
    elif isinstance(section_paths_value, (list, tuple)):
        if not all(isinstance(item, str) for item in section_paths_value):
            raise KnowledgeRetrievalError(
                f"Search result {chunk_id} has invalid section paths."
            )
        section_paths = tuple(section_paths_value)
    else:
        raise KnowledgeRetrievalError(
            f"Search result {chunk_id} has invalid section paths."
        )

    chunk_index = _read_document_field(document, "chunk_index")

    if chunk_index is not None:
        if isinstance(chunk_index, bool) or not isinstance(
            chunk_index, (int, float)
        ):
            raise KnowledgeRetrievalError(
                f"Search result {chunk_id} has an invalid chunk index."
            )

        if isinstance(chunk_index, float):
            if not math.isfinite(chunk_index) or not chunk_index.is_integer():
                raise KnowledgeRetrievalError(
                    f"Search result {chunk_id} has an invalid chunk index."
                )

            # Pinecone may return integer metadata as a float.
            chunk_index = int(chunk_index)

    return RetrievedKnowledgeChunk(
        chunk_id=chunk_id,
        score=score,
        content=content,
        document_id=_optional_string(
            _read_document_field(document, "document_id")
        ),
        document_title=_optional_string(
            _read_document_field(document, "document_title")
        ),
        document_type=_optional_string(
            _read_document_field(document, "document_type")
        ),
        source_filename=_optional_string(
            _read_document_field(document, "source_filename")
        ),
        section_path=_optional_string(
            _read_document_field(document, "section_path")
        ),
        section_paths=section_paths,
        chunk_index=chunk_index,
    )


def retrieve_knowledge(
    query: str,
    top_k: int = DEFAULT_RETRIEVAL_TOP_K,
    metadata_filter: Mapping[str, Any] | None = None,
    *,
    embedding_client: Any = None,
    embedding_settings: EmbeddingSettings | None = None,
    vector_store_settings: VectorStoreSettings | None = None,
    connection: PineconeConnection | None = None,
) -> KnowledgeRetrievalResponse:
    """Retrieve the most relevant healthcare MDM policy chunks.

    The function generates a query embedding locally through the existing
    OpenAI embedding module, then performs dense-vector search through
    Pinecone's Documents API.

    No documents or patient records are modified.
    """

    normalized_query = _validate_query(query)
    _validate_top_k(top_k)
    validated_filter = _validate_metadata_filter(metadata_filter)

    try:
        if embedding_settings is None:
            embedding_settings = get_embedding_settings()

        if connection is None:
            if vector_store_settings is None:
                vector_store_settings = get_vector_store_settings()

            connection = connect_to_pinecone(vector_store_settings)

        if not isinstance(connection, PineconeConnection):
            raise KnowledgeRetrievalConfigurationError(
                "connection must be a PineconeConnection."
            )

        vector_dimensions = connection.settings.dimensions

        if embedding_settings.dimensions != vector_dimensions:
            raise KnowledgeRetrievalConfigurationError(
                "Embedding and Pinecone dimensions do not match: "
                f"{embedding_settings.dimensions} != {vector_dimensions}."
            )

        embeddings = embed_texts(
            [normalized_query],
            client=embedding_client,
            settings=embedding_settings,
        )

        if len(embeddings) != 1:
            raise KnowledgeRetrievalError(
                "Expected exactly one query embedding."
            )

        query_embedding = _validate_query_embedding(
            embeddings[0],
            expected_dimensions=vector_dimensions,
        )

        search_response = connection.index.documents.search(
            namespace=connection.settings.namespace,
            score_by=[
                DenseVectorQuery(
                    field="chunk_text",
                    values=query_embedding,
                )
            ],
            top_k=top_k,
            include_fields=DEFAULT_INCLUDE_FIELDS,
            filter=validated_filter,
        )

        matches = tuple(
            _build_retrieved_chunk(document)
            for document in search_response.matches
        )

        return KnowledgeRetrievalResponse(
            query=normalized_query,
            namespace=connection.settings.namespace,
            matches=matches,
        )

    except KnowledgeRetrievalError:
        raise

    except Exception as exc:
        raise KnowledgeRetrievalError(
            "Knowledge retrieval failed. "
            "Check the embedding configuration and Pinecone connection."
        ) from exc
