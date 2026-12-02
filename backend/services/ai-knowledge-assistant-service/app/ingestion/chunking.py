"""Step 3 of ingestion: structure-aware recursive chunking.

Why this strategy for insurance documents (vs. fixed-size, sentence-only or semantic chunking):
* Policy wordings are organised as numbered sections and clauses ("4. Exclusions"). Answers usually live inside
  one clause, so chunks never cross a section boundary and every chunk carries its section title and page.
* Inside a section, paragraphs are packed up to ~450 tokens; a paragraph that is too long is split at sentence
  boundaries (never mid-sentence), and neighbouring chunks overlap by ~60 tokens so a clause cut at the edge
  is still retrievable.
* Fixed-size chunking cuts clauses in half; pure sentence chunks are too small to hold a condition and its
  exception together; semantic chunking needs extra embedding passes and is hard to debug — a later upgrade.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ingestion.extract import Page

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_NUMBERED_HEADING = re.compile(r"^((section|clause|part|article)\s+)?\d+(\.\d+)*[.)]?\s+\S.{0,78}$", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")


@dataclass
class Chunk:
    index: int
    section_title: str | None
    page_from: int | None
    page_to: int | None
    content: str


@dataclass
class _Block:
    section: str | None
    text: str
    page: int | None


def is_heading(line: str) -> str | None:
    """Return the heading text if the line looks like a heading (Markdown, numbered, or a short ALL-CAPS line)."""
    match = _MD_HEADING.match(line)
    if match:
        return match.group(2).strip()
    if len(line) > 80 or line.endswith((".", ",", ";", ":")):
        return None
    if _NUMBERED_HEADING.match(line) and not re.search(r"\d[\d,]*\s*(days|years|%|months)", line):
        return line.strip()
    letters = [c for c in line if c.isalpha()]
    if len(letters) >= 6 and all(c.isupper() for c in letters) and len(line.split()) <= 8:
        return line.strip().title()
    return None


def _blocks(pages: list[Page]) -> list[_Block]:
    """Paragraph blocks tagged with the current section heading and page number."""
    blocks: list[_Block] = []
    section: str | None = None

    def flush(lines: list[str], current_section: str | None, page: int | None) -> None:
        text = " ".join(lines).strip()
        if text:
            blocks.append(_Block(current_section, text, page))
        lines.clear()

    for page in pages:
        paragraph: list[str] = []
        for line in page.text.split("\n"):
            heading = is_heading(line.strip()) if line.strip() else None
            if heading:
                flush(paragraph, section, page.number)
                section = heading
            elif not line.strip():
                flush(paragraph, section, page.number)
            elif re.match(r"^\s*([-*•]|\d+[.)])\s+", line) or " | " in line:
                flush(paragraph, section, page.number)  # list items and table rows stay on their own lines
                paragraph.append(line.strip())
                flush(paragraph, section, page.number)
            else:
                paragraph.append(line.strip())
        flush(paragraph, section, page.number)
    return blocks


def _split_long(text: str, limit: int) -> list[str]:
    """Split a paragraph longer than ``limit`` at sentence ends (or words, as a last resort)."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(text):
        while len(sentence) > limit:  # a single enormous "sentence": cut at a word boundary
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            parts.append((current + " " + sentence[:cut]).strip())
            current, sentence = "", sentence[cut:].strip()
        if len(current) + len(sentence) + 1 > limit and current:
            parts.append(current.strip())
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def _tail(text: str, size: int) -> str:
    """The last whole sentences of ``text`` totalling at most ``size`` characters (the overlap)."""
    if size <= 0:
        return ""
    out = ""
    for sentence in reversed(_SENTENCE_END.split(text)):
        if len(out) + len(sentence) + 1 > size:
            break
        out = f"{sentence} {out}".strip()
    return out


def chunk_pages(pages: list[Page], target: int = 1800, overlap: int = 250, minimum: int = 200) -> list[Chunk]:
    chunks: list[Chunk] = []
    pending: list[tuple[str, int | None]] = []
    section: str | None = None

    def emit() -> None:
        if not pending:
            return
        content = "\n".join(text for text, _ in pending).strip()
        pages_seen = [p for _, p in pending if p is not None]
        if content:
            if chunks and len(content) < minimum and chunks[-1].section_title == section:
                # Too small on its own: append to the previous chunk of the same section.
                prev = chunks[-1]
                prev.content = f"{prev.content}\n{content}"
                prev.page_to = max([prev.page_to or 0, *pages_seen]) or prev.page_to
            else:
                chunks.append(
                    Chunk(
                        len(chunks),
                        section,
                        min(pages_seen) if pages_seen else None,
                        max(pages_seen) if pages_seen else None,
                        content,
                    )
                )
        pending.clear()

    for block in _blocks(pages):
        if block.section != section:
            emit()
            section = block.section
        for piece in _split_long(block.text, target):
            size = sum(len(t) + 1 for t, _ in pending)
            if pending and size + len(piece) > target:
                carry = _tail(pending[-1][0], overlap)
                carry_page = pending[-1][1]
                emit()
                if carry and carry != piece:
                    pending.append((carry, carry_page))
            pending.append((piece, block.page))
    emit()
    for i, chunk in enumerate(chunks):
        chunk.index = i
    return chunks
