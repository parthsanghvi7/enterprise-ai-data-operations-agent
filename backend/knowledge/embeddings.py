"""OpenAI embedding generation for enterprise knowledge documents."""

import math
import os
from dataclasses import dataclass

from dotenv import load_dotenv

from backend.agent.client import create_openai_client
from backend.knowledge.chunker import KnowledgeChunk


DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_DIMENSIONS = 1536
DEFAULT_EMBEDDING_BATCH_SIZE = 64


class EmbeddingError(RuntimeError):
    """Raised when embedding generation fails or returns invalid data."""


@dataclass(frozen=True)
class EmbeddingSettings:
    """Configuration for the knowledge embedding service."""

    model: str
    dimensions: int
    batch_size: int


@dataclass(frozen=True)
class EmbeddedKnowledgeChunk:
    """A knowledge chunk paired with its generated embedding."""

    chunk_id: str
    embedding: tuple[float, ...]
    metadata: dict


def get_embedding_settings() -> EmbeddingSettings:
    """Load and validate embedding configuration."""

    load_dotenv()

    model = os.getenv(
        "OPENAI_EMBEDDING_MODEL",
        DEFAULT_EMBEDDING_MODEL,
    ).strip()

    if not model:
        raise ValueError("OPENAI_EMBEDDING_MODEL cannot be empty.")

    raw_dimensions = os.getenv(
        "OPENAI_EMBEDDING_DIMENSIONS",
        str(DEFAULT_EMBEDDING_DIMENSIONS),
    )

    try:
        dimensions = int(raw_dimensions)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "OPENAI_EMBEDDING_DIMENSIONS must be an integer."
        ) from error

    if dimensions <= 0:
        raise ValueError(
            "OPENAI_EMBEDDING_DIMENSIONS must be greater than zero."
        )

    raw_batch_size = os.getenv(
        "OPENAI_EMBEDDING_BATCH_SIZE",
        str(DEFAULT_EMBEDDING_BATCH_SIZE),
    )

    try:
        batch_size = int(raw_batch_size)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "OPENAI_EMBEDDING_BATCH_SIZE must be an integer."
        ) from error

    if not 1 <= batch_size <= 2048:
        raise ValueError(
            "OPENAI_EMBEDDING_BATCH_SIZE must be between 1 and 2048."
        )

    return EmbeddingSettings(
        model=model,
        dimensions=dimensions,
        batch_size=batch_size,
    )


def _validate_texts(texts: list[str]) -> None:
    """Validate embedding inputs before making API requests."""

    if not isinstance(texts, list):
        raise ValueError("Embedding inputs must be provided as a list.")

    for index, text in enumerate(texts):
        if not isinstance(text, str) or not text.strip():
            raise ValueError(
                f"Embedding input at index {index} must be a non-empty string."
            )


def _extract_embeddings(
    response,
    expected_count: int,
    expected_dimensions: int,
) -> list[tuple[float, ...]]:
    """Validate and order embedding vectors returned by the API."""

    response_data = getattr(response, "data", None)

    if not isinstance(response_data, (list, tuple)):
        raise EmbeddingError(
            "OpenAI embedding response is missing its data collection."
        )

    if len(response_data) != expected_count:
        raise EmbeddingError(
            "OpenAI returned an unexpected number of embeddings."
        )

    ordered_embeddings: list[tuple[float, ...] | None] = [
        None
    ] * expected_count

    for item in response_data:
        index = getattr(item, "index", None)
        vector = getattr(item, "embedding", None)

        if (
            isinstance(index, bool)
            or not isinstance(index, int)
            or not 0 <= index < expected_count
        ):
            raise EmbeddingError(
                "OpenAI returned an invalid embedding index."
            )

        if ordered_embeddings[index] is not None:
            raise EmbeddingError(
                "OpenAI returned duplicate embedding indexes."
            )

        if not isinstance(vector, (list, tuple)):
            raise EmbeddingError(
                f"Embedding at index {index} is not a valid vector."
            )

        if len(vector) != expected_dimensions:
            raise EmbeddingError(
                f"Embedding at index {index} has {len(vector)} dimensions; "
                f"expected {expected_dimensions}."
            )

        validated_vector = []

        for value in vector:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise EmbeddingError(
                    f"Embedding at index {index} contains an invalid value."
                )

            validated_vector.append(float(value))

        ordered_embeddings[index] = tuple(validated_vector)

    if any(vector is None for vector in ordered_embeddings):
        raise EmbeddingError(
            "OpenAI response is missing one or more embedding indexes."
        )

    return ordered_embeddings


def embed_texts(
    texts: list[str],
    client=None,
    settings: EmbeddingSettings | None = None,
) -> list[tuple[float, ...]]:
    """
    Generate embeddings for text inputs in batches.

    Results retain the same order as the input texts.
    """

    _validate_texts(texts)

    if not texts:
        return []

    resolved_settings = settings or get_embedding_settings()
    resolved_client = client or create_openai_client()

    all_embeddings = []

    for start in range(0, len(texts), resolved_settings.batch_size):
        batch = texts[
            start:start + resolved_settings.batch_size
        ]

        try:
            response = resolved_client.embeddings.create(
                model=resolved_settings.model,
                input=batch,
                dimensions=resolved_settings.dimensions,
            )
        except Exception as error:
            raise EmbeddingError(
                f"OpenAI embedding request failed for batch "
                f"starting at input index {start}."
            ) from error

        batch_embeddings = _extract_embeddings(
            response=response,
            expected_count=len(batch),
            expected_dimensions=resolved_settings.dimensions,
        )

        all_embeddings.extend(batch_embeddings)

    return all_embeddings


def embed_knowledge_chunks(
    chunks: list[KnowledgeChunk],
    client=None,
    settings: EmbeddingSettings | None = None,
) -> list[EmbeddedKnowledgeChunk]:
    """
    Generate embeddings for knowledge chunks while preserving metadata.
    """

    if not isinstance(chunks, list):
        raise ValueError("Knowledge chunks must be provided as a list.")

    for index, chunk in enumerate(chunks):
        if not isinstance(chunk, KnowledgeChunk):
            raise ValueError(
                f"Input at index {index} is not a KnowledgeChunk."
            )

    if not chunks:
        return []

    embeddings = embed_texts(
        texts=[chunk.content for chunk in chunks],
        client=client,
        settings=settings,
    )

    embedded_chunks = []

    for chunk, embedding in zip(chunks, embeddings):
        metadata = {
            "document_id": chunk.document_id,
            "document_title": chunk.document_title,
            "document_type": chunk.document_type,
            "source_filename": chunk.source_filename,
            "section_path": " > ".join(chunk.section_path),
            "section_paths": [
                " > ".join(path)
                for path in chunk.section_paths
            ],
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
        }

        embedded_chunks.append(
            EmbeddedKnowledgeChunk(
                chunk_id=chunk.chunk_id,
                embedding=embedding,
                metadata=metadata,
            )
        )

    return embedded_chunks