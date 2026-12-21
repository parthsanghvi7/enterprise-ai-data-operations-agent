from dataclasses import dataclass
import re

from backend.knowledge.document_loader import KnowledgeDocument


DEFAULT_CHUNK_SIZE = 1200
DEFAULT_CHUNK_OVERLAP = 150

HEADING_PATTERN = re.compile(r"^(?P<level>#{1,6})\s+(?P<title>.+?)\s*#*\s*$")
SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class KnowledgeChunk:
    """A section-aware piece of a source knowledge document."""

    chunk_id: str
    document_id: str
    document_title: str
    document_type: str
    source_filename: str
    section_path: tuple[str, ...]
    chunk_index: int
    content: str
    section_paths: tuple[tuple[str, ...], ...] = ()


def _is_table_block(lines: list[str]) -> bool:
    """Identify a consecutive block of Markdown table rows."""

    non_empty = [line for line in lines if line.strip()]

    return (
        len(non_empty) >= 2
        and all("|" in line for line in non_empty)
    )


def _split_long_text(text: str, max_size: int) -> list[str]:
    """Split oversized prose at sentence boundaries, then word boundaries."""

    if len(text) <= max_size:
        return [text]

    sentences = SENTENCE_PATTERN.split(text)
    pieces = []
    current = ""

    for sentence in sentences:
        if len(sentence) > max_size:
            if current:
                pieces.append(current)
                current = ""

            words = sentence.split()
            word_part = ""

            for word in words:
                candidate = f"{word_part} {word}".strip()

                if len(candidate) > max_size and word_part:
                    pieces.append(word_part)
                    word_part = word
                else:
                    word_part = candidate

            if word_part:
                current = word_part

            continue

        candidate = f"{current} {sentence}".strip()

        if len(candidate) > max_size and current:
            pieces.append(current)
            current = sentence
        else:
            current = candidate

    if current:
        pieces.append(current)

    return pieces


def _split_table_block(lines: list[str], max_size: int) -> list[str]:
    """
    Split a large Markdown table by rows.

    Each resulting fragment repeats the original header and separator
    rows so that the fragment retains its column context.
    """

    if len(lines) <= 2:
        return ["\n".join(lines)]

    header = lines[0]
    has_separator = bool(re.search(r"\|?\s*:?-{3,}", lines[1]))

    if has_separator:
        separator = lines[1]
        data_rows = lines[2:]
        table_prefix = [header, separator]
    else:
        data_rows = lines[1:]
        table_prefix = [header]

    fragments = []
    current_rows = []

    for row in data_rows:
        candidate_rows = current_rows + [row]
        candidate = "\n".join(table_prefix + candidate_rows)

        if len(candidate) > max_size and current_rows:
            fragments.append(
                "\n".join(table_prefix + current_rows)
            )
            current_rows = [row]
        else:
            current_rows = candidate_rows

    if current_rows:
        fragments.append(
            "\n".join(table_prefix + current_rows)
        )

    return fragments


def _split_block(block: str, max_size: int) -> list[str]:
    """Split an oversized prose or table block without discarding content."""

    lines = block.splitlines()

    if _is_table_block(lines):
        return _split_table_block(lines, max_size)

    return _split_long_text(block, max_size)


def _extract_sections(
    content: str,
) -> list[tuple[tuple[str, ...], list[str]]]:
    """
    Parse Markdown into ordered sections.

    Each section contains its active heading hierarchy and content blocks.
    Headings inside fenced code blocks are treated as code.
    """

    sections = []
    heading_stack: list[tuple[int, str]] = []
    section_blocks: list[str] = []
    current_block_lines: list[str] = []
    inside_code_fence = False
    code_fence_marker = None

    def flush_block() -> None:
        nonlocal current_block_lines

        block = "\n".join(current_block_lines).strip()

        if block:
            section_blocks.append(block)

        current_block_lines = []

    def flush_section() -> None:
        flush_block()

        if section_blocks:
            path = tuple(title for _, title in heading_stack)
            sections.append((path, list(section_blocks)))
            section_blocks.clear()

    for line in content.splitlines():
        stripped = line.strip()

        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]

            if not inside_code_fence:
                inside_code_fence = True
                code_fence_marker = marker
            elif marker == code_fence_marker:
                inside_code_fence = False
                code_fence_marker = None

            current_block_lines.append(line)
            continue

        heading_match = (
            None if inside_code_fence else HEADING_PATTERN.match(line)
        )

        if heading_match:
            flush_section()

            level = len(heading_match.group("level"))
            title = heading_match.group("title").strip()

            heading_stack = [
                item for item in heading_stack if item[0] < level
            ]
            heading_stack.append((level, title))
            continue

        if not stripped:
            flush_block()
        else:
            current_block_lines.append(line)

    flush_section()

    return sections


def _common_section_path(
    paths: list[tuple[str, ...]],
) -> tuple[str, ...]:
    """Return the common heading hierarchy shared by all supplied paths."""

    if not paths:
        return ()

    common = []

    for values in zip(*paths):
        if len(set(values)) != 1:
            break

        common.append(values[0])

    return tuple(common)


def _block_length(blocks: list[tuple[tuple[str, ...], str]]) -> int:
    """Calculate combined block length, including Markdown separators."""

    return (
        sum(len(text) for _, text in blocks)
        + max(0, len(blocks) - 1) * 2
    )


def _pack_blocks(
    sections: list[tuple[tuple[str, ...], list[str]]],
    chunk_size: int,
    chunk_overlap: int,
) -> list[tuple[str, tuple[tuple[str, ...], ...]]]:
    """
    Pack blocks across adjacent sections of one document.

    Each section label is attached to its first content block.
    This prevents heading-only chunks when a section contains
    a large table or paragraph.
    """

    blocks: list[tuple[tuple[str, ...], str]] = []

    for section_path, section_blocks in sections:
        if section_path:
            section_label = "Section: " + " > ".join(section_path)
        else:
            section_label = "Section: General"

        section_pieces = []

        for block in section_blocks:
            for piece in _split_block(block, chunk_size):
                section_pieces.append(piece)

        if section_pieces:
            # Attach the section label to its first content block.
            section_pieces[0] = (
                f"{section_label}\n\n{section_pieces[0]}"
            )
        else:
            # Preserve headings for genuinely empty sections.
            section_pieces.append(section_label)

        for piece in section_pieces:
            blocks.append((section_path, piece))

    packed_chunks = []
    current_blocks: list[tuple[tuple[str, ...], str]] = []

    for section_path, text in blocks:
        proposed = current_blocks + [(section_path, text)]

        if current_blocks and _block_length(proposed) > chunk_size:
            content = "\n\n".join(
                block_text for _, block_text in current_blocks
            )

            paths = tuple(
                dict.fromkeys(path for path, _ in current_blocks)
            )

            packed_chunks.append((content, paths))

            # Carry complete trailing blocks into the next chunk.
            overlap_blocks = []

            for previous in reversed(current_blocks):
                candidate = [previous] + overlap_blocks

                if _block_length(candidate) > chunk_overlap:
                    break

                overlap_blocks = candidate

            # Ensure overlap and the next block fit together.
            while (
                overlap_blocks
                and _block_length(
                    overlap_blocks + [(section_path, text)]
                ) > chunk_size
            ):
                overlap_blocks.pop(0)

            current_blocks = overlap_blocks

        current_blocks.append((section_path, text))

    if current_blocks:
        content = "\n\n".join(
            block_text for _, block_text in current_blocks
        )

        paths = tuple(
            dict.fromkeys(path for path, _ in current_blocks)
        )

        packed_chunks.append((content, paths))

    return packed_chunks


def chunk_knowledge_documents(
    documents: list[KnowledgeDocument],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[KnowledgeChunk]:
    """
    Convert loaded knowledge documents into section-aware chunks.

    Adjacent sections can share a chunk, but different source documents
    are never combined.

    Args:
        documents: Documents returned by load_knowledge_documents().
        chunk_size: Target maximum content size in characters.
        chunk_overlap: Target overlap in characters between chunks.

    Returns:
        Ordered KnowledgeChunk objects with stable IDs.

    Raises:
        ValueError: If chunk_size or chunk_overlap is invalid.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")

    if chunk_overlap < 0:
        raise ValueError("chunk_overlap cannot be negative.")

    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size.")

    chunks: list[KnowledgeChunk] = []

    for document in documents:
        sections = _extract_sections(document.content)

        packed_chunks = _pack_blocks(
            sections=sections,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        for chunk_index, (body, section_paths) in enumerate(packed_chunks):
            chunk = KnowledgeChunk(
                chunk_id=(
                    f"{document.document_id}-chunk-{chunk_index:04d}"
                ),
                document_id=document.document_id,
                document_title=document.title,
                document_type=document.document_type,
                source_filename=document.source_filename,
                section_path=_common_section_path(list(section_paths)),
                chunk_index=chunk_index,
                content=body,
                section_paths=section_paths,
            )

            chunks.append(chunk)

    return chunks