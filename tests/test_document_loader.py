import pytest

from backend.knowledge.document_loader import (
    KnowledgeDocument,
    load_knowledge_documents,
)


def create_document(directory, filename, content):
    """Helper to create a temporary Markdown document."""

    file_path = directory / filename
    file_path.write_text(content, encoding="utf-8")

    return file_path


def test_load_knowledge_documents_loads_all_project_policies():

    documents = load_knowledge_documents()

    assert len(documents) == 7

    assert all(
        isinstance(document, KnowledgeDocument)
        for document in documents
    )

    document_ids = [
        document.document_id
        for document in documents
    ]

    assert document_ids == [
        "POL-001",
        "POL-002",
        "POL-003",
        "POL-004",
        "POL-005",
        "POL-006",
        "REF-001",
    ]


def test_load_knowledge_documents_extracts_metadata():

    documents = load_knowledge_documents()

    first_document = documents[0]

    assert first_document.document_id == "POL-001"

    assert (
        first_document.title
        == "Patient Data Quality Standards"
    )

    assert first_document.document_type == "POLICY"

    assert (
        first_document.source_filename
        == "POL-001_data_quality_standards.md"
    )

    assert first_document.content.startswith(
        "# POL-001: Patient Data Quality Standards"
    )


def test_load_knowledge_documents_identifies_reference_documents():

    documents = load_knowledge_documents()

    reference_documents = [
        document
        for document in documents
        if document.document_type == "REFERENCE"
    ]

    assert len(reference_documents) == 1

    assert reference_documents[0].document_id == "REF-001"

    assert (
        reference_documents[0].title
        == "Patient Master Data Dictionary"
    )


def test_load_knowledge_documents_preserves_original_content(tmp_path):

    original_content = (
        "# POL-001: Example Policy\n\n"
        "## Purpose\n\n"
        "This is a test policy.\n"
    )

    create_document(
        tmp_path,
        "POL-001_example_policy.md",
        original_content,
    )

    documents = load_knowledge_documents(tmp_path)

    assert documents[0].content == original_content


def test_load_knowledge_documents_uses_deterministic_order(tmp_path):

    create_document(
        tmp_path,
        "POL-003_third_policy.md",
        "# POL-003: Third Policy\n",
    )

    create_document(
        tmp_path,
        "POL-001_first_policy.md",
        "# POL-001: First Policy\n",
    )

    create_document(
        tmp_path,
        "REF-001_reference.md",
        "# REF-001: Reference Document\n",
    )

    documents = load_knowledge_documents(tmp_path)

    assert [
        document.document_id
        for document in documents
    ] == [
        "POL-001",
        "POL-003",
        "REF-001",
    ]


def test_load_knowledge_documents_rejects_missing_directory(tmp_path):

    missing_directory = tmp_path / "missing"

    with pytest.raises(FileNotFoundError):
        load_knowledge_documents(missing_directory)


def test_load_knowledge_documents_rejects_file_instead_of_directory(tmp_path):

    file_path = tmp_path / "not_a_directory.txt"
    file_path.write_text("test", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        load_knowledge_documents(file_path)


def test_load_knowledge_documents_rejects_empty_directory(tmp_path):

    with pytest.raises(
        ValueError,
        match="No Markdown documents found",
    ):
        load_knowledge_documents(tmp_path)


def test_load_knowledge_documents_rejects_empty_document(tmp_path):

    create_document(
        tmp_path,
        "POL-001_empty_policy.md",
        "   \n   ",
    )

    with pytest.raises(
        ValueError,
        match="Knowledge document is empty",
    ):
        load_knowledge_documents(tmp_path)


def test_load_knowledge_documents_rejects_invalid_filename(tmp_path):

    create_document(
        tmp_path,
        "invalid_policy.md",
        "# Invalid Policy\n",
    )

    with pytest.raises(
        ValueError,
        match="Invalid knowledge document filename",
    ):
        load_knowledge_documents(tmp_path)


def test_load_knowledge_documents_rejects_missing_heading(tmp_path):

    create_document(
        tmp_path,
        "POL-001_missing_heading.md",
        "This document has content but no top-level heading.\n",
    )

    with pytest.raises(
        ValueError,
        match="does not contain a top-level Markdown heading",
    ):
        load_knowledge_documents(tmp_path)


def test_load_knowledge_documents_rejects_duplicate_document_ids(tmp_path):

    create_document(
        tmp_path,
        "POL-001_first_policy.md",
        "# POL-001: First Policy\n",
    )

    create_document(
        tmp_path,
        "POL-001_second_policy.md",
        "# POL-001: Second Policy\n",
    )

    with pytest.raises(
        ValueError,
        match="Duplicate document ID discovered",
    ):
        load_knowledge_documents(tmp_path)


def test_load_knowledge_documents_rejects_invalid_utf8(tmp_path):

    file_path = tmp_path / "POL-001_invalid_encoding.md"

    file_path.write_bytes(b"\xff\xfe\xfa")

    with pytest.raises(UnicodeDecodeError):
        load_knowledge_documents(tmp_path)