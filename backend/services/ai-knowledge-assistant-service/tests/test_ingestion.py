"""Unit tests: validation, extraction (PDF/DOCX/TXT/MD), cleaning, chunking, embeddings."""

from __future__ import annotations

import io
import itertools
import math

import pytest

from app.embeddings import HashingEmbedder, embedding_text
from app.ingestion.chunking import chunk_pages, is_heading
from app.ingestion.extract import IngestionError, Page, clean_pages, detect_mime, extract
from tests.pdfmaker import make_pdf

MB = 1024 * 1024


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("a.exe", b"MZ...", "UNSUPPORTED_TYPE"),
        ("a.pdf", b"not a pdf", "CONTENT_MISMATCH"),
        ("a.docx", b"PK\x03\x04garbage", "CONTENT_MISMATCH"),
        ("a.txt", b"\x00\x01binary", "CONTENT_MISMATCH"),
        ("a.txt", b"", "EMPTY_FILE"),
        ("a.txt", b"x" * (MB + 1), "FILE_TOO_LARGE"),
    ],
)
def test_upload_validation(name: str, data: bytes, code: str) -> None:
    with pytest.raises(IngestionError) as caught:
        detect_mime(name, data, MB)
    assert caught.value.code == code


def test_pdf_extraction_keeps_pages_and_drops_headers() -> None:
    header = "ACME Insurance - Confidential"
    pdf = make_pdf(
        [
            [header, "1. Cover", "We pay hospital bills after admission.", "Page 1 of 3"],
            [header, "2. Waiting periods", "An initial waiting period of 30 days applies.", "Page 2 of 3"],
            [header, "3. Exclusions", "Cosmetic treatment is not covered.", "Page 3 of 3"],
        ]
    )
    assert detect_mime("wording.pdf", pdf, MB) == "application/pdf"
    doc = extract(pdf, "application/pdf")
    assert doc.page_count == 3
    text = "\n".join(p.text for p in doc.pages)
    assert "30 days" in text and header not in text and "Page 2 of 3" not in text
    chunks = chunk_pages(doc.pages, 1800, 250, 10)
    assert [(c.section_title, c.page_from) for c in chunks] == [
        ("1. Cover", 1),
        ("2. Waiting periods", 2),
        ("3. Exclusions", 3),
    ]


def test_scanned_pdf_without_text_fails_clearly() -> None:
    with pytest.raises(IngestionError) as caught:
        extract(make_pdf([[""], [""]]), "application/pdf")
    assert caught.value.code == "NO_TEXT_LAYER"


def test_docx_headings_become_sections() -> None:
    from docx import Document

    document = Document()
    document.add_heading("Claims guide", level=1)
    document.add_paragraph("Tell us within 24 hours of an emergency admission.")
    document.add_heading("Documents", level=2)
    document.add_paragraph("Send the discharge summary and the original bills.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Deadline", "30 days"
    buf = io.BytesIO()
    document.save(buf)
    data = buf.getvalue()
    mime = detect_mime("guide.docx", data, MB)
    chunks = chunk_pages(extract(data, mime).pages, 1800, 250, 10)
    assert [c.section_title for c in chunks] == ["Claims guide", "Documents"]
    assert "Deadline | 30 days" in chunks[1].content


def test_text_cleaning() -> None:
    [page] = clean_pages([Page(None, "Hospital-\nisation  is\tcovered.\r\n\n\n\n12\nEnd")])
    assert page.text == "Hospitalisation is covered.\n\nEnd"


@pytest.mark.parametrize(
    ("line", "heading"),
    [
        ("## Waiting periods", "Waiting periods"),
        ("4. Waiting periods", "4. Waiting periods"),
        ("Section 2.1 Sum insured", "Section 2.1 Sum insured"),
        ("EXCLUSIONS AND LIMITS", "Exclusions And Limits"),
        ("A 30 days waiting period applies.", None),
        ("2. 30 days after discharge", None),
    ],
)
def test_heading_detection(line: str, heading: str | None) -> None:
    assert is_heading(line) == heading


def test_long_sections_split_at_sentences_with_overlap() -> None:
    sentences = [f"Clause sentence number {i} explains a rule in some detail." for i in range(60)]
    chunks = chunk_pages([Page(None, "## Rules\n" + " ".join(sentences))], target=600, overlap=120, minimum=100)
    assert len(chunks) > 3
    assert all(len(c.content) <= 600 + 120 for c in chunks)
    assert all(c.content.rstrip().endswith(".") for c in chunks)  # never cut mid-sentence
    for prev, nxt in itertools.pairwise(chunks):
        last_sentence = prev.content.rsplit(". ", 1)[-1]
        assert last_sentence.rstrip(".") in nxt.content  # overlap carries the previous sentence
    assert {c.section_title for c in chunks} == {"Rules"}


def test_tiny_trailing_piece_merges_into_previous_chunk() -> None:
    chunks = chunk_pages([Page(None, "## A\n" + "Long text sentence here. " * 20 + "\n\nTiny.")], 400, 0, 50)
    assert chunks[-1].content.endswith("Tiny.")


def test_hashing_embedder() -> None:
    emb = HashingEmbedder()
    a, b, c = emb.embed_passages(["waiting period for claims", "claims waiting periods", "free look cancellation"])
    assert len(a) == 384 and math.isclose(sum(v * v for v in a), 1.0, rel_tol=1e-6)
    cos = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731
    assert cos(a, b) > 0.6 > cos(a, c)
    assert emb.embed_query("the what is a") == [0.0] * 384 or max(map(abs, emb.embed_query("the what is a"))) == 0
    assert embedding_text("Wording", "4. Waiting", "Text") == "Wording — 4. Waiting\nText"
