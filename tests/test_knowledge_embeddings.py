from types import SimpleNamespace

import pytest

import backend.knowledge.embeddings as embeddings

from backend.knowledge.chunker import chunk_knowledge_documents
from backend.knowledge.document_loader import KnowledgeDocument


@pytest.fixture(autouse=True)
def disable_dotenv_loading(monkeypatch):
    monkeypatch.setattr(
        embeddings,
        "load_dotenv",
        lambda: False,
    )


def make_settings(
    batch_size=64,
    dimensions=3,
):
    return embeddings.EmbeddingSettings(
        model="test-embedding-model",
        dimensions=dimensions,
        batch_size=batch_size,
    )


def make_document():
    return KnowledgeDocument(
        document_id="POL-001",
        title="Patient Data Quality Standards",
        document_type="POLICY",
        source_filename="POL-001_data_quality_standards.md",
        content=(
            "# Patient Data Quality Standards\n\n"
            "## Completeness\n\n"
            "Patient records must contain complete identifiers.\n\n"
            "## Accuracy\n\n"
            "Patient information must be accurate."
        ),
    )


def make_chunks():
    return chunk_knowledge_documents(
        [make_document()],
        chunk_size=1200,
        chunk_overlap=0,
    )


def make_response(vectors, indexes=None):
    if indexes is None:
        indexes = list(range(len(vectors)))

    return SimpleNamespace(
        data=[
            SimpleNamespace(
                index=index,
                embedding=vector,
            )
            for index, vector in zip(indexes, vectors)
        ]
    )


class FakeEmbeddingsAPI:
    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)

        if self.error:
            raise self.error

        return self.responses.pop(0)


class FakeOpenAIClient:
    def __init__(self, responses=None, error=None):
        self.embeddings = FakeEmbeddingsAPI(
            responses=responses,
            error=error,
        )


def test_embedding_settings_use_defaults(monkeypatch):
    monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_EMBEDDING_DIMENSIONS", raising=False)
    monkeypatch.delenv("OPENAI_EMBEDDING_BATCH_SIZE", raising=False)

    settings = embeddings.get_embedding_settings()

    assert settings.model == embeddings.DEFAULT_EMBEDDING_MODEL
    assert settings.dimensions == embeddings.DEFAULT_EMBEDDING_DIMENSIONS
    assert settings.batch_size == embeddings.DEFAULT_EMBEDDING_BATCH_SIZE


def test_embedding_settings_read_environment_variables(monkeypatch):
    monkeypatch.setenv(
        "OPENAI_EMBEDDING_MODEL",
        "custom-embedding-model",
    )
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", "768")
    monkeypatch.setenv("OPENAI_EMBEDDING_BATCH_SIZE", "32")

    settings = embeddings.get_embedding_settings()

    assert settings.model == "custom-embedding-model"
    assert settings.dimensions == 768
    assert settings.batch_size == 32


def test_embedding_settings_reject_empty_model(monkeypatch):
    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "   ")

    with pytest.raises(
        ValueError,
        match="OPENAI_EMBEDDING_MODEL cannot be empty",
    ):
        embeddings.get_embedding_settings()


@pytest.mark.parametrize(
    "value",
    ["abc", "1.5", ""],
)
def test_embedding_settings_reject_invalid_dimensions(
    monkeypatch,
    value,
):
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", value)

    with pytest.raises(
        ValueError,
        match="OPENAI_EMBEDDING_DIMENSIONS must be an integer",
    ):
        embeddings.get_embedding_settings()


@pytest.mark.parametrize("value", ["0", "-1"])
def test_embedding_settings_reject_non_positive_dimensions(
    monkeypatch,
    value,
):
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", value)

    with pytest.raises(
        ValueError,
        match="OPENAI_EMBEDDING_DIMENSIONS must be greater than zero",
    ):
        embeddings.get_embedding_settings()


@pytest.mark.parametrize(
    "value",
    ["abc", "1.5", ""],
)
def test_embedding_settings_reject_invalid_batch_size(
    monkeypatch,
    value,
):
    monkeypatch.setenv("OPENAI_EMBEDDING_BATCH_SIZE", value)

    with pytest.raises(
        ValueError,
        match="OPENAI_EMBEDDING_BATCH_SIZE must be an integer",
    ):
        embeddings.get_embedding_settings()


@pytest.mark.parametrize("value", ["0", "-1", "2049"])
def test_embedding_settings_reject_out_of_range_batch_size(
    monkeypatch,
    value,
):
    monkeypatch.setenv("OPENAI_EMBEDDING_BATCH_SIZE", value)

    with pytest.raises(
        ValueError,
        match="OPENAI_EMBEDDING_BATCH_SIZE must be between 1 and 2048",
    ):
        embeddings.get_embedding_settings()


def test_embed_texts_returns_vectors_in_input_order():
    client = FakeOpenAIClient(
        responses=[
            make_response(
                vectors=[
                    [0.1, 0.2, 0.3],
                    [0.4, 0.5, 0.6],
                ],
                indexes=[1, 0],
            )
        ]
    )

    result = embeddings.embed_texts(
        texts=["First text", "Second text"],
        client=client,
        settings=make_settings(),
    )

    assert result == [
        (0.4, 0.5, 0.6),
        (0.1, 0.2, 0.3),
    ]


def test_embed_texts_uses_configured_model_and_dimensions():
    client = FakeOpenAIClient(
        responses=[
            make_response([[0.1, 0.2, 0.3]])
        ]
    )

    embeddings.embed_texts(
        texts=["Patient data quality"],
        client=client,
        settings=make_settings(),
    )

    assert client.embeddings.calls == [
        {
            "model": "test-embedding-model",
            "input": ["Patient data quality"],
            "dimensions": 3,
        }
    ]


def test_embed_texts_processes_inputs_in_batches():
    client = FakeOpenAIClient(
        responses=[
            make_response([
                [0.1, 0.2, 0.3],
                [0.4, 0.5, 0.6],
            ]),
            make_response([
                [0.7, 0.8, 0.9],
            ]),
        ]
    )

    result = embeddings.embed_texts(
        texts=["First", "Second", "Third"],
        client=client,
        settings=make_settings(batch_size=2),
    )

    assert len(result) == 3
    assert len(client.embeddings.calls) == 2

    assert client.embeddings.calls[0]["input"] == [
        "First",
        "Second",
    ]
    assert client.embeddings.calls[1]["input"] == ["Third"]


def test_embed_texts_returns_empty_list_without_api_call():
    client = FakeOpenAIClient()

    result = embeddings.embed_texts(
        texts=[],
        client=client,
        settings=make_settings(),
    )

    assert result == []
    assert client.embeddings.calls == []


@pytest.mark.parametrize(
    "texts",
    [
        ["Valid text", ""],
        ["Valid text", "   "],
        ["Valid text", None],
    ],
)
def test_embed_texts_rejects_invalid_inputs(texts):
    client = FakeOpenAIClient()

    with pytest.raises(
        ValueError,
        match="must be a non-empty string",
    ):
        embeddings.embed_texts(
            texts=texts,
            client=client,
            settings=make_settings(),
        )

    assert client.embeddings.calls == []


def test_embed_texts_rejects_non_list_input():
    with pytest.raises(
        ValueError,
        match="must be provided as a list",
    ):
        embeddings.embed_texts(
            texts=("First", "Second"),
            client=FakeOpenAIClient(),
            settings=make_settings(),
        )


def test_embed_texts_rejects_missing_response_data():
    client = FakeOpenAIClient(
        responses=[SimpleNamespace()]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="missing its data collection",
    ):
        embeddings.embed_texts(
            texts=["Test"],
            client=client,
            settings=make_settings(),
        )


def test_embed_texts_rejects_wrong_number_of_vectors():
    client = FakeOpenAIClient(
        responses=[
            make_response([
                [0.1, 0.2, 0.3],
            ])
        ]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="unexpected number",
    ):
        embeddings.embed_texts(
            texts=["First", "Second"],
            client=client,
            settings=make_settings(),
        )


def test_embed_texts_rejects_duplicate_indexes():
    client = FakeOpenAIClient(
        responses=[
            make_response(
                vectors=[
                    [0.1, 0.2, 0.3],
                    [0.4, 0.5, 0.6],
                ],
                indexes=[0, 0],
            )
        ]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="duplicate embedding indexes",
    ):
        embeddings.embed_texts(
            texts=["First", "Second"],
            client=client,
            settings=make_settings(),
        )


def test_embed_texts_rejects_invalid_indexes():
    client = FakeOpenAIClient(
        responses=[
            make_response(
                vectors=[[0.1, 0.2, 0.3]],
                indexes=[5],
            )
        ]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="invalid embedding index",
    ):
        embeddings.embed_texts(
            texts=["Test"],
            client=client,
            settings=make_settings(),
        )


def test_embed_texts_rejects_wrong_vector_dimensions():
    client = FakeOpenAIClient(
        responses=[
            make_response([[0.1, 0.2]])
        ]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="has 2 dimensions; expected 3",
    ):
        embeddings.embed_texts(
            texts=["Test"],
            client=client,
            settings=make_settings(),
        )


@pytest.mark.parametrize(
    "vector",
    [
        [0.1, float("nan"), 0.3],
        [0.1, float("inf"), 0.3],
        [0.1, "invalid", 0.3],
        [0.1, True, 0.3],
    ],
)
def test_embed_texts_rejects_invalid_vector_values(vector):
    client = FakeOpenAIClient(
        responses=[make_response([vector])]
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="invalid value",
    ):
        embeddings.embed_texts(
            texts=["Test"],
            client=client,
            settings=make_settings(),
        )


def test_embed_texts_wraps_api_errors():
    client = FakeOpenAIClient(
        error=RuntimeError("Simulated API failure")
    )

    with pytest.raises(
        embeddings.EmbeddingError,
        match="OpenAI embedding request failed",
    ) as error:
        embeddings.embed_texts(
            texts=["Test"],
            client=client,
            settings=make_settings(),
        )

    assert isinstance(error.value.__cause__, RuntimeError)


def test_embed_knowledge_chunks_preserves_ids_and_metadata():
    chunks = make_chunks()

    vectors = [
        [0.1, 0.2, 0.3]
        for _ in chunks
    ]

    client = FakeOpenAIClient(
        responses=[make_response(vectors)]
    )

    result = embeddings.embed_knowledge_chunks(
        chunks=chunks,
        client=client,
        settings=make_settings(),
    )

    assert len(result) == len(chunks)

    for original, embedded in zip(chunks, result):
        assert embedded.chunk_id == original.chunk_id
        assert len(embedded.embedding) == 3

        assert embedded.metadata["document_id"] == original.document_id
        assert embedded.metadata["document_title"] == original.document_title
        assert embedded.metadata["document_type"] == original.document_type
        assert embedded.metadata["source_filename"] == original.source_filename
        assert embedded.metadata["chunk_index"] == original.chunk_index
        assert embedded.metadata["content"] == original.content


def test_embed_knowledge_chunks_preserves_section_paths():
    chunks = make_chunks()

    client = FakeOpenAIClient(
        responses=[
            make_response([
                [0.1, 0.2, 0.3]
                for _ in chunks
            ])
        ]
    )

    result = embeddings.embed_knowledge_chunks(
        chunks=chunks,
        client=client,
        settings=make_settings(),
    )

    for original, embedded in zip(chunks, result):
        assert embedded.metadata["section_path"] == " > ".join(
            original.section_path
        )

        assert embedded.metadata["section_paths"] == [
            " > ".join(path)
            for path in original.section_paths
        ]


def test_embed_knowledge_chunks_returns_empty_list_without_api_call():
    client = FakeOpenAIClient()

    result = embeddings.embed_knowledge_chunks(
        chunks=[],
        client=client,
        settings=make_settings(),
    )

    assert result == []
    assert client.embeddings.calls == []


def test_embed_knowledge_chunks_rejects_invalid_input():
    with pytest.raises(
        ValueError,
        match="not a KnowledgeChunk",
    ):
        embeddings.embed_knowledge_chunks(
            chunks=["invalid chunk"],
            client=FakeOpenAIClient(),
            settings=make_settings(),
        )