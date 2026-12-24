"""Tests for semantic healthcare MDM knowledge retrieval."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.knowledge.embeddings import EmbeddingSettings
from backend.knowledge.retriever import (
    KnowledgeRetrievalConfigurationError,
    KnowledgeRetrievalError,
    RetrievedKnowledgeChunk,
    _build_retrieved_chunk,
    _validate_query,
    _validate_query_embedding,
    _validate_top_k,
    retrieve_knowledge,
)
from backend.knowledge.vector_store import (
    PineconeConnection,
    VectorStoreSettings,
)


@pytest.fixture
def embedding_settings():
    return EmbeddingSettings(
        model="text-embedding-3-small",
        dimensions=3,
        batch_size=64,
    )


@pytest.fixture
def vector_store_settings():
    return VectorStoreSettings(
        api_key="test-api-key",
        index_name="enterprise-knowledge",
        namespace="healthcare-mdm-policies",
        dimensions=3,
        metric="cosine",
    )


class FakeDocument:
    """Minimal representation of a Pinecone search result."""

    def __init__(self, document_id, score, fields):
        self.id = document_id
        self.score = score
        self._fields = fields

    def get(self, field, default=None):
        return self._fields.get(field, default)


class FakeDocumentsAPI:
    """Mock Pinecone Documents API."""

    def __init__(self, matches=None):
        self.matches = matches or []
        self.search_calls = []

    def search(self, **kwargs):
        self.search_calls.append(kwargs)

        return SimpleNamespace(
            matches=self.matches,
            namespace=kwargs["namespace"],
        )


@pytest.fixture
def fake_connection(vector_store_settings):
    documents_api = FakeDocumentsAPI()

    index = SimpleNamespace(documents=documents_api)

    connection = PineconeConnection(
        client=Mock(),
        index=index,
        index_description=Mock(),
        settings=vector_store_settings,
    )

    return connection, documents_api


def make_document(
    document_id="POL-001-chunk-0000",
    score=0.91,
    content="Patient identity data must be validated.",
    **overrides,
):
    fields = {
        "content": content,
        "document_id": "POL-001",
        "document_title": "Data Quality Standards",
        "document_type": "POL",
        "source_filename": "POL-001_data_quality_standards.md",
        "section_path": "Data Quality > Validation",
        "section_paths": ["Data Quality", "Validation"],
        "chunk_index": 0,
    }

    fields.update(overrides)

    return FakeDocument(
        document_id=document_id,
        score=score,
        fields=fields,
    )


# ---------------------------------------------------------------------
# Query validation
# ---------------------------------------------------------------------


def test_validate_query_strips_whitespace():
    assert _validate_query("  duplicate patient records  ") == (
        "duplicate patient records"
    )


@pytest.mark.parametrize(
    "query",
    [
        "",
        "   ",
        "\n\t",
    ],
)
def test_validate_query_rejects_empty_queries(query):
    with pytest.raises(KnowledgeRetrievalConfigurationError):
        _validate_query(query)


def test_validate_query_rejects_non_string():
    with pytest.raises(KnowledgeRetrievalConfigurationError):
        _validate_query(None)


# ---------------------------------------------------------------------
# top_k validation
# ---------------------------------------------------------------------


@pytest.mark.parametrize("top_k", [1, 5, 100])
def test_validate_top_k_accepts_valid_values(top_k):
    _validate_top_k(top_k)


@pytest.mark.parametrize(
    "top_k",
    [
        0,
        -1,
        101,
        1.5,
        True,
        "5",
        None,
    ],
)
def test_validate_top_k_rejects_invalid_values(top_k):
    with pytest.raises(KnowledgeRetrievalConfigurationError):
        _validate_top_k(top_k)


# ---------------------------------------------------------------------
# Query embedding validation
# ---------------------------------------------------------------------


def test_validate_query_embedding_accepts_valid_tuple():
    result = _validate_query_embedding(
        (0.1, 0.2, 0.3),
        expected_dimensions=3,
    )

    assert result == [0.1, 0.2, 0.3]


def test_validate_query_embedding_accepts_integer_values():
    result = _validate_query_embedding(
        [1, 2, 3],
        expected_dimensions=3,
    )

    assert result == [1.0, 2.0, 3.0]


def test_validate_query_embedding_rejects_wrong_dimensions():
    with pytest.raises(
        KnowledgeRetrievalError,
        match="dimension mismatch",
    ):
        _validate_query_embedding(
            [0.1, 0.2],
            expected_dimensions=3,
        )


@pytest.mark.parametrize(
    "embedding",
    [
        "not-an-embedding",
        None,
        123,
    ],
)
def test_validate_query_embedding_rejects_invalid_container(embedding):
    with pytest.raises(KnowledgeRetrievalError):
        _validate_query_embedding(
            embedding,
            expected_dimensions=3,
        )


@pytest.mark.parametrize(
    "embedding",
    [
        [0.1, True, 0.3],
        [0.1, "invalid", 0.3],
        [0.1, float("nan"), 0.3],
        [0.1, float("inf"), 0.3],
    ],
)
def test_validate_query_embedding_rejects_invalid_values(embedding):
    with pytest.raises(KnowledgeRetrievalError):
        _validate_query_embedding(
            embedding,
            expected_dimensions=3,
        )


# ---------------------------------------------------------------------
# Pinecone result parsing
# ---------------------------------------------------------------------


def test_build_retrieved_chunk_preserves_metadata():
    document = make_document()

    result = _build_retrieved_chunk(document)

    assert isinstance(result, RetrievedKnowledgeChunk)
    assert result.chunk_id == "POL-001-chunk-0000"
    assert result.score == 0.91
    assert result.content == "Patient identity data must be validated."
    assert result.document_id == "POL-001"
    assert result.document_title == "Data Quality Standards"
    assert result.document_type == "POL"
    assert result.source_filename == (
        "POL-001_data_quality_standards.md"
    )
    assert result.section_path == "Data Quality > Validation"
    assert result.section_paths == (
        "Data Quality",
        "Validation",
    )
    assert result.chunk_index == 0


def test_build_retrieved_chunk_supports_mapping_results():
    document = {
        "id": "POL-002-chunk-0001",
        "score": 0.85,
        "content": "Duplicate identification policy.",
        "document_id": "POL-002",
        "section_paths": ["Duplicate Identification"],
        "chunk_index": 1,
    }

    result = _build_retrieved_chunk(document)

    assert result.chunk_id == "POL-002-chunk-0001"
    assert result.score == 0.85
    assert result.document_id == "POL-002"
    assert result.section_paths == ("Duplicate Identification",)


def test_build_retrieved_chunk_rejects_missing_id():
    document = FakeDocument(
        document_id=None,
        score=0.9,
        fields={"content": "Policy content."},
    )

    with pytest.raises(
        KnowledgeRetrievalError,
        match="missing its document ID",
    ):
        _build_retrieved_chunk(document)


def test_build_retrieved_chunk_rejects_missing_content():
    document = FakeDocument(
        document_id="POL-001-chunk-0000",
        score=0.9,
        fields={},
    )

    with pytest.raises(
        KnowledgeRetrievalError,
        match="missing its chunk content",
    ):
        _build_retrieved_chunk(document)


@pytest.mark.parametrize(
    "score",
    [
        None,
        True,
        "0.9",
        float("nan"),
        float("inf"),
    ],
)
def test_build_retrieved_chunk_rejects_invalid_scores(score):
    document = make_document(score=score)

    with pytest.raises(KnowledgeRetrievalError):
        _build_retrieved_chunk(document)


def test_build_retrieved_chunk_rejects_invalid_section_paths():
    document = make_document(
        section_paths=["Valid section", 123],
    )

    with pytest.raises(KnowledgeRetrievalError):
        _build_retrieved_chunk(document)


def test_build_retrieved_chunk_rejects_invalid_chunk_index():
    document = make_document(chunk_index=True)

    with pytest.raises(KnowledgeRetrievalError):
        _build_retrieved_chunk(document)


def test_build_retrieved_chunk_accepts_integral_float_chunk_index():
    document = make_document(chunk_index=10.0)

    result = _build_retrieved_chunk(document)

    assert result.chunk_index == 10
    assert isinstance(result.chunk_index, int)


@pytest.mark.parametrize(
    "chunk_index",
    [
        10.5,
        float("nan"),
        float("inf"),
        "10",
        True,
    ],
)


def test_build_retrieved_chunk_rejects_invalid_numeric_chunk_index(
    chunk_index,
):
    document = make_document(chunk_index=chunk_index)

    with pytest.raises(
        KnowledgeRetrievalError,
        match="invalid chunk index",
    ):
        _build_retrieved_chunk(document)


# ---------------------------------------------------------------------
# Complete retrieval workflow
# ---------------------------------------------------------------------


def test_retrieve_knowledge_returns_ranked_results(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    documents_api.matches = [
        make_document(
            document_id="POL-001-chunk-0000",
            score=0.95,
        ),
        make_document(
            document_id="POL-002-chunk-0001",
            score=0.82,
            content="Duplicate identification requirements.",
        ),
    ]

    embedding_mock = Mock(return_value=[(0.1, 0.2, 0.3)])

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        embedding_mock,
    )

    response = retrieve_knowledge(
        query="  What are the patient identity validation rules?  ",
        top_k=5,
        embedding_settings=embedding_settings,
        connection=connection,
    )

    assert response.query == (
        "What are the patient identity validation rules?"
    )
    assert response.namespace == "healthcare-mdm-policies"
    assert len(response.matches) == 2

    assert response.matches[0].chunk_id == "POL-001-chunk-0000"
    assert response.matches[0].score == 0.95

    assert response.matches[1].chunk_id == "POL-002-chunk-0001"
    assert response.matches[1].score == 0.82

    embedding_mock.assert_called_once()

    assert len(documents_api.search_calls) == 1


def test_retrieve_knowledge_uses_correct_pinecone_search_parameters(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[(0.1, 0.2, 0.3)]),
    )

    retrieve_knowledge(
        query="golden record survivorship",
        top_k=7,
        embedding_settings=embedding_settings,
        connection=connection,
    )

    search_arguments = documents_api.search_calls[0]

    assert search_arguments["namespace"] == "healthcare-mdm-policies"
    assert search_arguments["top_k"] == 7

    assert search_arguments["score_by"][0].field == "chunk_text"
    assert search_arguments["score_by"][0].values == [0.1, 0.2, 0.3]

    assert "content" in search_arguments["include_fields"]
    assert "document_id" in search_arguments["include_fields"]
    assert search_arguments["filter"] is None


def test_retrieve_knowledge_passes_metadata_filter(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    metadata_filter = {
        "document_type": {"$eq": "POL"}
    }

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[(0.1, 0.2, 0.3)]),
    )

    retrieve_knowledge(
        query="patient data quality",
        metadata_filter=metadata_filter,
        embedding_settings=embedding_settings,
        connection=connection,
    )

    assert documents_api.search_calls[0]["filter"] == metadata_filter


def test_retrieve_knowledge_returns_empty_matches(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, _ = fake_connection

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[(0.1, 0.2, 0.3)]),
    )

    response = retrieve_knowledge(
        query="question with no matching policies",
        embedding_settings=embedding_settings,
        connection=connection,
    )

    assert response.matches == ()


def test_retrieve_knowledge_rejects_dimension_mismatch(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    invalid_settings = EmbeddingSettings(
        model="text-embedding-3-small",
        dimensions=4,
        batch_size=64,
    )

    embedding_mock = Mock()

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        embedding_mock,
    )

    with pytest.raises(
        KnowledgeRetrievalConfigurationError,
        match="dimensions do not match",
    ):
        retrieve_knowledge(
            query="patient identity validation",
            embedding_settings=invalid_settings,
            connection=connection,
        )

    embedding_mock.assert_not_called()
    assert documents_api.search_calls == []


def test_retrieve_knowledge_rejects_invalid_embedding(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[(0.1, 0.2)]),
    )

    with pytest.raises(
        KnowledgeRetrievalError,
        match="dimension mismatch",
    ):
        retrieve_knowledge(
            query="patient identity validation",
            embedding_settings=embedding_settings,
            connection=connection,
        )

    assert documents_api.search_calls == []


def test_retrieve_knowledge_rejects_multiple_embeddings(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[
            (0.1, 0.2, 0.3),
            (0.4, 0.5, 0.6),
        ]),
    )

    with pytest.raises(
        KnowledgeRetrievalError,
        match="exactly one query embedding",
    ):
        retrieve_knowledge(
            query="patient identity validation",
            embedding_settings=embedding_settings,
            connection=connection,
        )

    assert documents_api.search_calls == []


def test_retrieve_knowledge_rejects_invalid_filter(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    embedding_mock = Mock()

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        embedding_mock,
    )

    with pytest.raises(KnowledgeRetrievalConfigurationError):
        retrieve_knowledge(
            query="patient identity validation",
            metadata_filter=["invalid"],
            embedding_settings=embedding_settings,
            connection=connection,
        )

    embedding_mock.assert_not_called()
    assert documents_api.search_calls == []


def test_retrieve_knowledge_wraps_pinecone_errors(
    embedding_settings,
    fake_connection,
    monkeypatch,
):
    connection, documents_api = fake_connection

    def raise_search_error(**kwargs):
        raise RuntimeError("Simulated Pinecone failure")

    documents_api.search = raise_search_error

    monkeypatch.setattr(
        "backend.knowledge.retriever.embed_texts",
        Mock(return_value=[(0.1, 0.2, 0.3)]),
    )

    with pytest.raises(
        KnowledgeRetrievalError,
        match="Knowledge retrieval failed",
    ):
        retrieve_knowledge(
            query="patient identity validation",
            embedding_settings=embedding_settings,
            connection=connection,
        )
