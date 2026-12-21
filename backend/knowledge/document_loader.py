from dataclasses import dataclass
from pathlib import Path
import re


# Resolve the project root independently of the terminal's working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_POLICY_DIRECTORY = PROJECT_ROOT / "policies"

# Expected filename format:
# POL-001_data_quality_standards.md
# REF-001_patient_master_data_dictionary.md
FILENAME_PATTERN = re.compile(
    r"^(?P<prefix>POL|REF)-(?P<number>\d{3})_[a-z0-9_]+\.md$"
)

# Extract the first top-level Markdown heading.
HEADING_PATTERN = re.compile(
    r"^#\s+(.+?)\s*$",
    re.MULTILINE,
)


@dataclass(frozen=True)
class KnowledgeDocument:
    """
    Represents one source document loaded from the knowledge base.
    """

    document_id: str
    title: str
    document_type: str
    source_filename: str
    content: str


def _extract_document_metadata(filename: str) -> tuple[str, str]:
    """
    Derive document ID and type from the source filename.

    Examples:
        POL-001_data_quality_standards.md
        -> ("POL-001", "POLICY")

        REF-001_patient_master_data_dictionary.md
        -> ("REF-001", "REFERENCE")
    """

    match = FILENAME_PATTERN.fullmatch(filename)

    if not match:
        raise ValueError(
            f"Invalid knowledge document filename: {filename!r}. "
            "Expected a filename such as "
            "'POL-001_document_name.md' or "
            "'REF-001_document_name.md'."
        )

    prefix = match.group("prefix")
    number = match.group("number")

    document_id = f"{prefix}-{number}"

    document_type = (
        "POLICY" if prefix == "POL" else "REFERENCE"
    )

    return document_id, document_type


def _extract_title(content: str, filename: str) -> str:
    """
    Extract the first top-level Markdown heading.

    The document ID prefix is removed from the title.

    Example:
        # POL-001: Patient Data Quality Standards

        Returns:
            Patient Data Quality Standards
    """

    match = HEADING_PATTERN.search(content)

    if not match:
        raise ValueError(
            f"Document {filename!r} does not contain "
            "a top-level Markdown heading."
        )

    heading = match.group(1).strip()

    # Remove a matching document ID from the heading.
    document_id, _ = _extract_document_metadata(filename)

    heading_pattern = re.compile(
        rf"^{re.escape(document_id)}\s*:\s*",
        re.IGNORECASE,
    )

    title = heading_pattern.sub("", heading).strip()

    if not title:
        raise ValueError(
            f"Document {filename!r} has an empty document title."
        )

    return title


def load_knowledge_documents(
    policy_directory: str | Path | None = None,
) -> list[KnowledgeDocument]:
    """
    Load and validate all Markdown knowledge documents.

    Behaviour:
        1. Resolve the policy directory.
        2. Discover Markdown files in deterministic order.
        3. Validate filenames and document IDs.
        4. Read UTF-8 content.
        5. Reject empty documents.
        6. Extract titles and metadata.
        7. Return structured KnowledgeDocument objects.

    Args:
        policy_directory:
            Optional directory containing Markdown documents.
            Defaults to the project's policies/ directory.

    Returns:
        A list of KnowledgeDocument objects.

    Raises:
        FileNotFoundError:
            If the policy directory does not exist.

        NotADirectoryError:
            If the supplied path is not a directory.

        ValueError:
            If a document is invalid or no Markdown files exist.

        UnicodeDecodeError:
            If a document cannot be decoded as UTF-8.
    """

    directory = (
        Path(policy_directory)
        if policy_directory is not None
        else DEFAULT_POLICY_DIRECTORY
    )

    if not directory.exists():
        raise FileNotFoundError(
            f"Knowledge document directory does not exist: {directory}"
        )

    if not directory.is_dir():
        raise NotADirectoryError(
            f"Knowledge document path is not a directory: {directory}"
        )

    markdown_files = sorted(
        directory.glob("*.md"),
        key=lambda path: path.name.casefold(),
    )

    if not markdown_files:
        raise ValueError(
            f"No Markdown documents found in: {directory}"
        )

    documents = []
    discovered_document_ids = set()

    for file_path in markdown_files:

        document_id, document_type = _extract_document_metadata(
            file_path.name
        )

        if document_id in discovered_document_ids:
            raise ValueError(
                f"Duplicate document ID discovered: {document_id}"
            )

        discovered_document_ids.add(document_id)

        content = file_path.read_text(encoding="utf-8")

        if not content.strip():
            raise ValueError(
                f"Knowledge document is empty: {file_path.name}"
            )

        title = _extract_title(
            content=content,
            filename=file_path.name,
        )

        document = KnowledgeDocument(
            document_id=document_id,
            title=title,
            document_type=document_type,
            source_filename=file_path.name,
            content=content,
        )

        documents.append(document)

    return documents