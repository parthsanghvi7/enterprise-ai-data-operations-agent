"""Pinecone connection and index validation for enterprise knowledge retrieval."""

import os
from dataclasses import dataclass, field
from typing import Callable

from dotenv import load_dotenv
from pinecone import Pinecone


DEFAULT_PINECONE_INDEX_NAME = "enterprise-knowledge"
DEFAULT_PINECONE_NAMESPACE = "healthcare-mdm-policies"
DEFAULT_VECTOR_DIMENSIONS = 1536
DEFAULT_VECTOR_METRIC = "cosine"


class VectorStoreConfigurationError(ValueError):
    """Raised when vector-store configuration is missing or invalid."""


class PineconeConnectionError(RuntimeError):
    """Raised when a Pinecone connection or API operation fails."""


class PineconeIndexValidationError(RuntimeError):
    """Raised when the configured Pinecone index is incompatible."""


@dataclass(frozen=True)
class VectorStoreSettings:
    """Configuration required to connect to the Pinecone vector store."""

    api_key: str = field(repr=False)
    index_name: str
    namespace: str
    dimensions: int
    metric: str


@dataclass(frozen=True)
class PineconeConnection:
    """Validated Pinecone client and index connection."""

    client: object = field(repr=False)
    index: object = field(repr=False)
    index_description: object = field(repr=False)
    settings: VectorStoreSettings


def get_vector_store_settings() -> VectorStoreSettings:
    """Load and validate Pinecone and vector configuration."""

    load_dotenv()

    api_key = os.getenv("PINECONE_API_KEY", "").strip()
    index_name = os.getenv(
        "PINECONE_INDEX_NAME",
        DEFAULT_PINECONE_INDEX_NAME,
    ).strip()
    namespace = os.getenv(
        "PINECONE_NAMESPACE",
        DEFAULT_PINECONE_NAMESPACE,
    ).strip()
    raw_dimensions = os.getenv(
        "OPENAI_EMBEDDING_DIMENSIONS",
        str(DEFAULT_VECTOR_DIMENSIONS),
    ).strip()
    metric = os.getenv(
        "PINECONE_METRIC",
        DEFAULT_VECTOR_METRIC,
    ).strip().lower()

    if not api_key:
        raise VectorStoreConfigurationError(
            "PINECONE_API_KEY is missing or empty."
        )

    if not index_name:
        raise VectorStoreConfigurationError(
            "PINECONE_INDEX_NAME cannot be empty."
        )

    if not namespace:
        raise VectorStoreConfigurationError(
            "PINECONE_NAMESPACE cannot be empty."
        )

    try:
        dimensions = int(raw_dimensions)
    except (TypeError, ValueError) as error:
        raise VectorStoreConfigurationError(
            "OPENAI_EMBEDDING_DIMENSIONS must be an integer."
        ) from error

    if dimensions <= 0:
        raise VectorStoreConfigurationError(
            "OPENAI_EMBEDDING_DIMENSIONS must be greater than zero."
        )

    if not metric:
        raise VectorStoreConfigurationError(
            "PINECONE_METRIC cannot be empty."
        )

    return VectorStoreSettings(
        api_key=api_key,
        index_name=index_name,
        namespace=namespace,
        dimensions=dimensions,
        metric=metric,
    )


def create_pinecone_client(
    settings: VectorStoreSettings | None = None,
    client_factory: Callable | None = None,
):
    """Initialize a Pinecone client without modifying remote resources."""

    resolved_settings = settings or get_vector_store_settings()
    resolved_factory = client_factory or Pinecone

    try:
        return resolved_factory(api_key=resolved_settings.api_key)
    except Exception as error:
        raise PineconeConnectionError(
            "Could not initialize the Pinecone client."
        ) from error


def validate_index_description(
    description,
    settings: VectorStoreSettings,
) -> None:
    """Verify that the existing index matches the embedding configuration."""

    actual_name = getattr(description, "name", None)

    if actual_name != settings.index_name:
        raise PineconeIndexValidationError(
            f"Connected index name '{actual_name}' does not match "
            f"configured index '{settings.index_name}'."
        )

    status = getattr(description, "status", None)
    is_ready = getattr(status, "ready", None)

    if is_ready is not True:
        raise PineconeIndexValidationError(
            f"Pinecone index '{settings.index_name}' is not ready."
        )

    actual_dimensions = getattr(description, "dimension", None)

    if actual_dimensions != settings.dimensions:
        raise PineconeIndexValidationError(
            f"Index dimension is {actual_dimensions}; "
            f"configured embedding dimension is {settings.dimensions}."
        )

    actual_metric = getattr(description, "metric", None)

    if actual_metric is None:
        raise PineconeIndexValidationError(
            "Could not determine the Pinecone index similarity metric."
        )

    if actual_metric.lower() != settings.metric:
        raise PineconeIndexValidationError(
            f"Index metric is '{actual_metric}'; "
            f"configured metric is '{settings.metric}'."
        )


def connect_to_pinecone(
    settings: VectorStoreSettings | None = None,
    client_factory: Callable | None = None,
) -> PineconeConnection:
    """
    Connect to the configured existing index after validating its settings.

    This function does not create indexes or namespaces and does not
    insert, update, or delete vectors.
    """

    resolved_settings = settings or get_vector_store_settings()

    client = create_pinecone_client(
        settings=resolved_settings,
        client_factory=client_factory,
    )

    try:
        description = client.indexes.describe(
            resolved_settings.index_name
        )
    except Exception as error:
        raise PineconeConnectionError(
            f"Could not describe Pinecone index "
            f"'{resolved_settings.index_name}'. Check the API key, "
            "project permissions, and index name."
        ) from error

    validate_index_description(
        description=description,
        settings=resolved_settings,
    )

    try:
        index = client.index(name=resolved_settings.index_name)
    except Exception as error:
        raise PineconeConnectionError(
            f"Could not initialize the data-plane client for index "
            f"'{resolved_settings.index_name}'."
        ) from error

    return PineconeConnection(
        client=client,
        index=index,
        index_description=description,
        settings=resolved_settings,
    )
