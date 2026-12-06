"""
Document chunker — strips preamble, strips the 'Comments' section,
then splits into chunks.

Processing per PDF (pages grouped by source_path):

  1. Iterate pages in reading order.
  2. For each PDF, find the chapter heading line
     "{chapterNo}. {ChapterName}" and discard everything before it
     (table-of-contents / navigation preamble).
  3. On each subsequent page, search for a 'Comments' heading using
     regex; keep only the text *before* it.
  4. Collect the surviving page texts and split them with
     RecursiveCharacterTextSplitter, preserving all source metadata.

Each chunk's text is prefixed with a breadcrumb such as
"Chapter: X > Section: 1.2 – Y", and its section is stored as metadata.

Metadata added by this module (on top of what loader.py attaches):
  chunk_index    int  — 0-based position of this chunk within its chapter
  section_title  str  — numbered section heading ("1.2 – Y") in effect at the
                        chunk's start, or "" before the first section
  text_length    int  — character count of the chunk's final text
"""

from __future__ import annotations

import re
from itertools import groupby

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Matches lines like "Comments", "1,279  comments", "100 Comment" —
# an optional leading number (with commas) followed by the word comments.
_COMMENTS_RE = re.compile(r"(?m)^\s*(?:\d[\d,]*\s+)?[Cc]omments?\s*$")

# Numbered section headings like "1.2 – Overview" or "1.1 - Why invest?".
_SECTION_RE = re.compile(r"(?m)^[ \t]*(\d+)\.(\d+)[ \t]*[–—-][ \t]*(.+?)[ \t]*$")

# Dash-less headings like "15.1 Moving Average Convergence and Divergence (MACD)".
# Accepted only when the number belongs to the chapter and follows the previous section.
_BARE_SECTION_RE = re.compile(r"(?m)^[ \t]*(\d+)\.(\d+)[ \t]+([A-Z]\S*(?:[ \t]+\S+)+?)[ \t]*$")


def _truncate_at_comments(text: str) -> tuple[str, bool]:
    """
    Return (truncated_text, comments_was_found).

    If a 'Comments' heading is found, *truncated_text* is everything before
    that heading and *comments_was_found* is True.  Otherwise the original
    text is returned unchanged and *comments_was_found* is False.
    """
    match = _COMMENTS_RE.search(text)
    if match:
        return text[: match.start()], True
    return text, False


def _strip_preamble(pages: list[Document]) -> list[Document]:
    """
    For a single PDF's pages, find the heading line

      {chapterNo}. {ChapterName}

    and discard everything before it.  The pattern is *not* mistaken for
    table-of-contents lines like "{chapterNo}. {chapterNo} {ChapterName}".

    Updates *chapter_title* metadata with the extracted chapter name.
    """
    if not pages:
        return pages

    chapter_no = pages[0].metadata.get("chapter_no", 0)
    if not chapter_no:
        return pages

    # Matches e.g. "1. Background" but NOT "1. 1 Background".
    heading_re = re.compile(
        rf"^({chapter_no})\.\s+(?!\1\b)(.+)$", re.MULTILINE,
    )

    result: list[Document] = []
    heading_found = False
    chapter_title = ""

    for doc in pages:
        if heading_found:
            result.append(doc)
            continue

        match = heading_re.search(doc.page_content)
        if match:
            heading_found = True
            chapter_title = match.group(2).strip()
            trimmed = doc.page_content[match.start() :]
            if trimmed.strip():
                result.append(Document(page_content=trimmed, metadata=doc.metadata))

    for doc in result:
        doc.metadata["chapter_title"] = chapter_title
    return result


def _section_title(match: re.Match[str]) -> str:
    return f"{match.group(1)}.{match.group(2)} – {match.group(3)}"


def _page_headings(page: Document, last_number: int) -> tuple[list[tuple[int, str]], int]:
    """
    Return (position, section_title) for each section heading on *page*, and the
    section number of the last heading seen. *last_number* is the number of the
    previous heading in the same chapter.
    """
    chapter_no = int(page.metadata.get("chapter_no", 0))
    candidates = [(match, False) for match in _SECTION_RE.finditer(page.page_content)]
    candidates += [(match, True) for match in _BARE_SECTION_RE.finditer(page.page_content)]

    headings: list[tuple[int, str]] = []
    for match, bare in sorted(candidates, key=lambda item: item[0].start()):
        number = int(match.group(2))
        if bare and (int(match.group(1)) != chapter_no or number != last_number + 1):
            continue
        last_number = number
        headings.append((match.start(), _section_title(match)))
    return headings, last_number


def _majority_section(
    segments: list[tuple[int, int, str]],
    start: int,
    end: int,
    fallback: str,
) -> str:
    """Return the section title covering the most characters of [start, end)."""
    coverage: dict[str, int] = {}
    for seg_start, seg_end, title in segments:
        overlap = min(seg_end, end) - max(seg_start, start)
        if overlap > 0:
            coverage[title] = coverage.get(title, 0) + overlap
    return max(coverage, key=lambda title: coverage[title]) if coverage else fallback


def _split_chapter(
    pages: list[Document],
    splitter: RecursiveCharacterTextSplitter,
) -> list[Document]:
    """
    Split one chapter's pages in order. Each chunk takes the section that covers
    most of its characters; a section carries over to following pages until the
    next heading.
    """
    chunks: list[Document] = []
    section = ""
    last_number = 0
    for page in pages:
        headings, last_number = _page_headings(page, last_number)
        bounds = [(0, section), *headings]
        segments = [
            (
                position,
                bounds[index + 1][0] if index + 1 < len(bounds) else len(page.page_content),
                title,
            )
            for index, (position, title) in enumerate(bounds)
        ]
        for chunk in splitter.split_documents([page]):
            start = chunk.metadata.pop("start_index")
            end = start + len(chunk.page_content)
            chunk.metadata["section_title"] = _majority_section(segments, start, end, section)
            chunks.append(chunk)
        if headings:
            section = headings[-1][1]
    return chunks


def chunk_documents(
    documents: list[Document],
    chunk_size: int = 500,
    chunk_overlap: int = 75,
) -> list[Document]:
    """
    Strip preamble & Comments section, then split into overlapping chunks.

    Args:
      documents:     Flat list of page-level Documents from the loader.
      chunk_size:    Maximum character length of each output chunk.
      chunk_overlap: Number of characters shared between adjacent chunks.

    Returns:
      Flat list of chunk Documents.  Each chunk carries the full metadata
      schema from loader.py plus:
        chunk_index    (int) — 0-based position within its chapter
        section_title  (str) — section heading in effect at the chunk start
        text_length    (int) — character count of the chunk text
    """
    # Sort by (source_path, chapter_no, page_number) so pages arrive in reading order.
    sorted_docs = sorted(
        documents,
        key=lambda d: (
            d.metadata.get("source_path", ""),
            d.metadata.get("chapter_no", 0),
            d.metadata.get("page_number", 0),
        ),
    )

    def _chapter_key(d: Document) -> tuple[str, int]:
        return (d.metadata.get("source_path", ""), d.metadata.get("chapter_no", 0))

    # Reading books: pages before the first CHAPTER heading are front matter.
    sorted_docs = [
        d
        for d in sorted_docs
        if not (d.metadata.get("is_reading_book") and not d.metadata.get("chapter_no"))
    ]

    filtered: list[Document] = []
    for _key, page_iter in groupby(sorted_docs, key=_chapter_key):
        pages = list(page_iter)

        # Step 1 — discard preamble before "{chapterNo}. {ChapterName}".
        # Reading books already start each chapter at its CHAPTER heading.
        if not pages[0].metadata.get("is_reading_book", False):
            pages = _strip_preamble(pages)

        # Step 2 — truncate at the "Comments" heading
        comments_encountered = False
        for doc in pages:
            if comments_encountered:
                continue

            truncated, found = _truncate_at_comments(doc.page_content)
            if found:
                comments_encountered = True

            if truncated.strip():
                filtered.append(Document(page_content=truncated, metadata=doc.metadata))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ".", " ", ""],
        add_start_index=True,
    )

    final_chunks: list[Document] = []
    for _key, chapter_iter in groupby(filtered, key=_chapter_key):
        for idx, chunk in enumerate(_split_chapter(list(chapter_iter), splitter)):
            chunk.metadata["chunk_index"] = idx
            breadcrumb: list[str] = []
            chapter_title = chunk.metadata.get("chapter_title", "")
            if chapter_title:
                breadcrumb.append(f"Chapter: {chapter_title}")
            section_title = chunk.metadata["section_title"]
            if section_title:
                breadcrumb.append(f"Section: {section_title}")
            if breadcrumb:
                chunk.page_content = f"{' > '.join(breadcrumb)}\n\n{chunk.page_content}"
            chunk.metadata["text_length"] = len(chunk.page_content)
            final_chunks.append(chunk)

    return final_chunks
