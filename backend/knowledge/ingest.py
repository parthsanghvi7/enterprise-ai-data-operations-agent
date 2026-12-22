"""Orchestrate ingestion of enterprise knowledge documents into Pinecone."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from backend.knowledge.chunker import chunk_knowledge_documents
from backend.knowledge.document_loader import load_knowledge_documents
from backend.knowledge.embeddings import (
    embed_knowledge_chunks,
    get_embedding_settings,
)
from backend.knowledge.vector_indexer import upsert_embedded_chunks
from backend.knowledge.vector_store import (
    connect_to_pinecone,
    get_vector_store_settings,
)


@dataclass(frozen=True)
class KnowledgeIngestionResult:
    """Summary of a knowledge ingestion run."""

    document_count: int
    chunk_count: int
    vector_count: int
    batch_count: int
    namespace: str | None
    embedding_model: str | None
    dimensions: int | None
    dry_run: bool


def run_knowledge_ingestion(
    policy_directory: str | Path | None = None,
    dry_run: bool = False,
) -> KnowledgeIngestionResult:
    """
    Load, chunk, embed, and upsert the project's knowledge documents.

    Dry-run mode performs only local document loading and chunking.
    It does not connect to OpenAI or Pinecone.
    """

    # Step 1: Load and validate source documents.
    documents = load_knowledge_documents(
        policy_directory=policy_directory
    )

    # Step 2: Create deterministic, section-aware chunks.
    chunks = chunk_knowledge_documents(documents)

    # Dry-run stops before any external API configuration or calls.
    if dry_run:
        return KnowledgeIngestionResult(
            document_count=len(documents),
            chunk_count=len(chunks),
            vector_count=0,
            batch_count=0,
            namespace=None,
            embedding_model=None,
            dimensions=None,
            dry_run=True,
        )

    # Step 3: Load both configurations.
    embedding_settings = get_embedding_settings()
    vector_settings = get_vector_store_settings()

    # Prevent spending embedding credits if dimensions do not match.
    if embedding_settings.dimensions != vector_settings.dimensions:
        raise ValueError(
            "Embedding and Pinecone dimensions do not match: "
            f"{embedding_settings.dimensions} versus "
            f"{vector_settings.dimensions}."
        )

    # Step 4: Validate the existing Pinecone index before embedding.
    connection = connect_to_pinecone(
        settings=vector_settings
    )

    # Step 5: Generate embeddings.
    embedded_chunks = embed_knowledge_chunks(
        chunks=chunks,
        settings=embedding_settings,
    )

    # Step 6: Upload vectors to the configured namespace.
    upsert_result = upsert_embedded_chunks(
        connection=connection,
        embedded_chunks=embedded_chunks,
    )

    return KnowledgeIngestionResult(
        document_count=len(documents),
        chunk_count=len(chunks),
        vector_count=upsert_result.vector_count,
        batch_count=upsert_result.batch_count,
        namespace=upsert_result.namespace,
        embedding_model=embedding_settings.model,
        dimensions=embedding_settings.dimensions,
        dry_run=False,
    )


def main() -> None:
    """Command-line entry point for knowledge ingestion."""

    parser = argparse.ArgumentParser(
        description=(
            "Ingest enterprise knowledge documents into Pinecone."
        )
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Load and chunk documents without calling OpenAI "
            "or Pinecone."
        ),
    )

    args = parser.parse_args()

    result = run_knowledge_ingestion(
        dry_run=args.dry_run
    )

    print("\nKnowledge ingestion summary")
    print("---------------------------")
    print(f"Documents loaded: {result.document_count}")
    print(f"Chunks generated: {result.chunk_count}")
    print(f"Vectors upserted: {result.vector_count}")
    print(f"Upload batches: {result.batch_count}")
    print(f"Namespace: {result.namespace or 'Not applicable'}")
    print(
        f"Embedding model: "
        f"{result.embedding_model or 'Not applicable'}"
    )
    print(
        f"Dimensions: "
        f"{result.dimensions or 'Not applicable'}"
    )
    print(f"Dry run: {result.dry_run}")


if __name__ == "__main__":
    main()
