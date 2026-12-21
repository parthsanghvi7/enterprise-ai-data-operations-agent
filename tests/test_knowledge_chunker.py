import pytest

from backend.knowledge.chunker import (
    chunk_knowledge_documents,
)
from backend.knowledge.document_loader import KnowledgeDocument


def make_document(content: str) -> KnowledgeDocument:
    return KnowledgeDocument(
        document_id="POL-001",
        title="Patient Data Quality Standards",
        document_type="POLICY",
        source_filename="POL-001_data_quality_standards.md",
        content=content,
    )


def test_chunks_a_document_into_knowledge_chunks():
    document = make_document(
        "# Policy\n\n"
        "## Data Quality\n\n"
        "Patient data must be accurate and complete."
    )

    chunks = chunk_knowledge_documents([document])

    assert len(chunks) == 1
    assert chunks[0].document_id == "POL-001"
    assert chunks[0].document_title == "Patient Data Quality Standards"
    assert chunks[0].document_type == "POLICY"
    assert chunks[0].source_filename == "POL-001_data_quality_standards.md"
    assert "Patient data must be accurate and complete." in chunks[0].content


def test_preserves_heading_hierarchy_in_section_path():
    document = make_document(
        "# Policy\n\n"
        "## Data Quality\n\n"
        "### Mandatory Checks\n\n"
        "Check patient identifiers."
    )

    chunks = chunk_knowledge_documents([document])

    assert chunks[0].section_path == (
        "Policy",
        "Data Quality",
        "Mandatory Checks",
    )

    assert "Policy > Data Quality > Mandatory Checks" in chunks[0].content


def test_combines_adjacent_small_sections_and_preserves_section_paths():
    document = make_document(
        "# Policy\n\n"
        "## Section One\n\n"
        "Content belonging to section one.\n\n"
        "## Section Two\n\n"
        "Content belonging to section two."
    )

    chunks = chunk_knowledge_documents([document])

    assert len(chunks) == 1

    chunk = chunks[0]

    assert chunk.section_path == ("Policy",)
    assert chunk.section_paths == (
        ("Policy", "Section One"),
        ("Policy", "Section Two"),
    )

    assert "Section: Policy > Section One" in chunk.content
    assert "Section: Policy > Section Two" in chunk.content
    assert "Content belonging to section one." in chunk.content
    assert "Content belonging to section two." in chunk.content


def test_assigns_sequential_chunk_indexes_and_stable_ids():
    document = make_document(
        "# Policy\n\n"
        "## Section One\n\n"
        "First paragraph.\n\n"
        "Second paragraph.\n\n"
        "Third paragraph."
    )

    first_run = chunk_knowledge_documents(
        [document],
        chunk_size=35,
        chunk_overlap=0,
    )
    second_run = chunk_knowledge_documents(
        [document],
        chunk_size=35,
        chunk_overlap=0,
    )

    assert [chunk.chunk_index for chunk in first_run] == list(
        range(len(first_run))
    )

    assert [chunk.chunk_id for chunk in first_run] == [
        chunk.chunk_id for chunk in second_run
    ]


def test_chunk_ids_are_unique_across_documents():
    first = make_document("# First Policy\n\nFirst content.")

    second = KnowledgeDocument(
        document_id="POL-002",
        title="Duplicate Identification",
        document_type="POLICY",
        source_filename="POL-002_duplicate_identification.md",
        content="# Second Policy\n\nSecond content.",
    )

    chunks = chunk_knowledge_documents([first, second])
    chunk_ids = [chunk.chunk_id for chunk in chunks]

    assert len(chunk_ids) == len(set(chunk_ids))


def test_splits_large_sections_into_multiple_chunks():
    document = make_document(
        "# Policy\n\n"
        "## Data Quality\n\n"
        + "\n\n".join(
            f"Paragraph {index}: " + ("patient data " * 10)
            for index in range(10)
        )
    )

    chunks = chunk_knowledge_documents(
        [document],
        chunk_size=200,
        chunk_overlap=0,
    )

    assert len(chunks) > 1
    assert all(chunk.section_path == ("Policy", "Data Quality") for chunk in chunks)


def test_applies_overlap_between_chunks():
    document = make_document(
        "# Policy\n\n"
        "## Data Quality\n\n"
        "Alpha paragraph content.\n\n"
        "Bravo paragraph content.\n\n"
        "Charlie paragraph content."
    )

    chunks = chunk_knowledge_documents(
        [document],
        chunk_size=100,
        chunk_overlap=40,
    )

    assert len(chunks) == 2

    assert "Bravo paragraph content." in chunks[0].content
    assert "Bravo paragraph content." in chunks[1].content

    assert "Alpha paragraph content." in chunks[0].content
    assert "Charlie paragraph content." in chunks[1].content


def test_preserves_markdown_table_content():
    document = make_document(
        "# Reference\n\n"
        "## Patient Fields\n\n"
        "| Field | Description |\n"
        "|---|---|\n"
        "| patient_id | Unique patient identifier |\n"
        "| date_of_birth | Patient date of birth |"
    )

    chunks = chunk_knowledge_documents([document])

    assert len(chunks) == 1
    assert "| Field | Description |" in chunks[0].content
    assert "| patient_id | Unique patient identifier |" in chunks[0].content
    assert "| date_of_birth | Patient date of birth |" in chunks[0].content


def test_repeats_table_header_when_large_table_is_split():
    document = make_document(
        "# Reference\n\n"
        "## Patient Fields\n\n"
        "| Field | Description |\n"
        "|---|---|\n"
        + "\n".join(
            f"| field_{index} | description_{index} |"
            for index in range(10)
        )
    )

    chunks = chunk_knowledge_documents(
        [document],
        chunk_size=100,
        chunk_overlap=0,
    )

    assert len(chunks) > 1

    for chunk in chunks:
        assert "| Field | Description |" in chunk.content
        assert "|---|---|" in chunk.content


def test_splits_oversized_paragraph_without_losing_words():
    original_text = " ".join(
        f"requirement{index}" for index in range(100)
    )

    document = make_document(
        "# Policy\n\n## Requirements\n\n" + original_text
    )

    chunks = chunk_knowledge_documents(
        [document],
        chunk_size=100,
        chunk_overlap=0,
    )

    combined_content = " ".join(chunk.content for chunk in chunks)

    for word in original_text.split():
        assert word in combined_content


def test_does_not_treat_headings_inside_fenced_code_as_sections():
    document = make_document(
        "# Policy\n\n"
        "## Implementation\n\n"
        "Example:\n\n"
        "```markdown\n"
        "## This is code, not a section\n"
        "```\n\n"
        "Actual implementation guidance."
    )

    chunks = chunk_knowledge_documents([document])

    assert len(chunks) == 1
    assert chunks[0].section_path == ("Policy", "Implementation")
    assert "## This is code, not a section" in chunks[0].content


def test_rejects_zero_or_negative_chunk_size():
    document = make_document("# Policy\n\nSome content.")

    with pytest.raises(ValueError, match="chunk_size"):
        chunk_knowledge_documents([document], chunk_size=0)


def test_rejects_negative_overlap():
    document = make_document("# Policy\n\nSome content.")

    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_knowledge_documents(
            [document],
            chunk_size=100,
            chunk_overlap=-1,
        )


def test_rejects_overlap_equal_to_or_greater_than_chunk_size():
    document = make_document("# Policy\n\nSome content.")

    with pytest.raises(ValueError, match="smaller than chunk_size"):
        chunk_knowledge_documents(
            [document],
            chunk_size=100,
            chunk_overlap=100,
        )


def test_handles_document_without_headings():
    document = make_document(
        "General knowledge without a Markdown heading."
    )

    chunks = chunk_knowledge_documents([document])

    assert len(chunks) == 1
    assert chunks[0].section_path == ()
    assert "Section: General" in chunks[0].content


def test_does_not_combine_chunks_from_different_documents():
    first = make_document(
        "# First Policy\n\n"
        "## Section One\n\n"
        "First document content."
    )

    second = KnowledgeDocument(
        document_id="POL-002",
        title="Duplicate Identification",
        document_type="POLICY",
        source_filename="POL-002_duplicate_identification.md",
        content=(
            "# Second Policy\n\n"
            "## Section One\n\n"
            "Second document content."
        ),
    )

    chunks = chunk_knowledge_documents([first, second])

    assert len(chunks) == 2
    assert chunks[0].document_id == "POL-001"
    assert chunks[1].document_id == "POL-002"

    assert "Second document content." not in chunks[0].content
    assert "First document content." not in chunks[1].content


def test_uses_revised_default_chunk_configuration():
    from backend.knowledge.chunker import (
        DEFAULT_CHUNK_OVERLAP,
        DEFAULT_CHUNK_SIZE,
    )

    assert DEFAULT_CHUNK_SIZE == 1200
    assert DEFAULT_CHUNK_OVERLAP == 150