"""Step 1-2 of ingestion: validate the upload, then extract and clean its text page by page.

Supported: PDF (text layer), Word .docx, plain text and Markdown. Scanned PDFs without a text layer fail with
NO_TEXT_LAYER — OCR is deliberately out of scope for v1 (it needs a heavy engine such as Tesseract).
"""

from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePath

MIME_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
}
MIN_TEXT_CHARS = 40


class IngestionError(Exception):
    """A document problem the uploader can fix (stored on the version as error_code / error_message)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Page:
    number: int | None  # 1-based for PDFs; None when the format has no pages
    text: str


@dataclass
class ExtractedDocument:
    pages: list[Page]
    page_count: int | None


# ---- validation ---------------------------------------------------------------------------------
def detect_mime(file_name: str, data: bytes, max_bytes: int) -> str:
    """Check extension, size and file signature ("magic bytes") so a renamed file cannot sneak in."""
    if not data:
        raise IngestionError("EMPTY_FILE", "The file is empty.")
    if len(data) > max_bytes:
        raise IngestionError("FILE_TOO_LARGE", f"The file is larger than {max_bytes // (1024 * 1024)} MB.")
    ext = PurePath(file_name).suffix.lower()
    mime = MIME_BY_EXTENSION.get(ext)
    if mime is None:
        raise IngestionError("UNSUPPORTED_TYPE", "Upload a PDF, Word (.docx), .txt or .md file.")
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise IngestionError("CONTENT_MISMATCH", "The file is not a valid PDF.")
    if ext == ".docx":
        if not data.startswith(b"PK"):
            raise IngestionError("CONTENT_MISMATCH", "The file is not a valid Word document.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise IngestionError("CONTENT_MISMATCH", "The file is not a valid Word document.")
        except zipfile.BadZipFile as exc:
            raise IngestionError("CONTENT_MISMATCH", "The file is not a valid Word document.") from exc
    if ext in (".txt", ".md") and b"\x00" in data[:4096]:
        raise IngestionError("CONTENT_MISMATCH", "The file is not a text file.")
    return mime


# ---- extraction ---------------------------------------------------------------------------------
def extract(data: bytes, mime: str) -> ExtractedDocument:
    if mime == "application/pdf":
        doc = _extract_pdf(data)
    elif mime == MIME_BY_EXTENSION[".docx"]:
        doc = ExtractedDocument([Page(None, _extract_docx(data))], None)
    else:
        doc = ExtractedDocument([Page(None, _decode_text(data))], None)
    pages = clean_pages(doc.pages)
    if sum(len(p.text.strip()) for p in pages) < MIN_TEXT_CHARS:
        if mime == "application/pdf":
            raise IngestionError(
                "NO_TEXT_LAYER", "No text found. Scanned PDFs need OCR, which is not supported yet; upload a text PDF."
            )
        raise IngestionError("NO_TEXT", "The document contains no readable text.")
    return ExtractedDocument(pages, doc.page_count)


def _extract_pdf(data: bytes) -> ExtractedDocument:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("ENCRYPTED_PDF", "The PDF is password-protected.")
        pages = [Page(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
    except IngestionError:
        raise
    except (PdfReadError, ValueError, KeyError) as exc:
        raise IngestionError("CORRUPT_FILE", "The PDF could not be read.") from exc
    return ExtractedDocument(pages, len(pages))


def _extract_docx(data: bytes) -> str:
    """Body text in document order; headings become Markdown headings so the chunker sees sections."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several unrelated types for corrupt files
        raise IngestionError("CORRUPT_FILE", "The Word document could not be read.") from exc
    lines: list[str] = []
    for block in document.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(block, document)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            match = re.match(r"Heading (\d)", style)
            if match or style == "Title":
                level = int(match.group(1)) if match else 1
                lines.append(f"{'#' * min(level, 6)} {text}")
            else:
                lines.append(text)
            lines.append("")
        elif tag == "tbl":
            for row in Table(block, document).rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
            lines.append("")
    return "\n".join(lines)


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise IngestionError("CORRUPT_FILE", "The text file encoding is not supported.")


# ---- cleaning -----------------------------------------------------------------------------------
_PAGE_NUMBER = re.compile(r"^\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*$", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_pages(pages: list[Page]) -> list[Page]:
    """Normalise whitespace, join hyphenated line breaks, drop page numbers and repeated headers/footers."""
    repeated = _repeated_lines(pages)
    out = []
    for page in pages:
        text = _CONTROL.sub("", page.text.replace("\r\n", "\n").replace("\r", "\n"))
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # "cover-\nage" → "coverage"
        kept = []
        for line in text.split("\n"):
            stripped = re.sub(r"[ \t\u00a0]+", " ", line).strip()
            if _PAGE_NUMBER.match(stripped) or (stripped and stripped in repeated):
                continue
            kept.append(stripped)
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
        out.append(Page(page.number, text))
    return out


def _repeated_lines(pages: list[Page]) -> set[str]:
    """Lines on more than half of the pages (running headers/footers) of documents with 3+ pages."""
    if len(pages) < 3:
        return set()
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({re.sub(r"\s+", " ", line).strip() for line in page.text.split("\n") if line.strip()})
    return {line for line, n in counts.items() if n > len(pages) / 2 and len(line) < 120}
