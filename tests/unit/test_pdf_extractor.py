"""Unit tests for PypdfExtractor."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.domain.ports import PdfExtractor
from youtube_book_agent.infrastructure.pdf import EmptyPdfError, PdfExtractionError, PypdfExtractor
from tests.helpers.pdf_fixtures import write_minimal_text_pdf


@pytest.fixture
def extractor() -> PypdfExtractor:
    return PypdfExtractor()


def test_extractor_satisfies_protocol(extractor: PypdfExtractor) -> None:
    assert isinstance(extractor, PdfExtractor)


def test_extract_text_and_title(extractor: PypdfExtractor, tmp_path: Path) -> None:
    pdf = write_minimal_text_pdf(
        tmp_path / "atomic_habits.pdf",
        "Habits compound over time.",
        title="Atomic Habits",
    )
    doc = extractor.extract(pdf)
    assert doc.origin == "pdf"
    assert doc.page_count == 1
    assert "Habits compound" in doc.text
    assert doc.title == "Atomic Habits"


def test_extract_falls_back_to_filename_stem(extractor: PypdfExtractor, tmp_path: Path) -> None:
    pdf = write_minimal_text_pdf(tmp_path / "my_book.pdf", "Hello from the book.")
    doc = extractor.extract(pdf)
    assert doc.title == "my_book"
    assert "Hello from the book" in doc.text


def test_missing_file_raises(extractor: PypdfExtractor, tmp_path: Path) -> None:
    with pytest.raises(PdfExtractionError, match="not found"):
        extractor.extract(tmp_path / "missing.pdf")


def test_non_pdf_suffix_raises(extractor: PypdfExtractor, tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not a pdf", encoding="utf-8")
    with pytest.raises(PdfExtractionError, match="\\.pdf"):
        extractor.extract(path)


def test_invalid_pdf_raises(extractor: PypdfExtractor, tmp_path: Path) -> None:
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not-a-real-pdf")
    with pytest.raises(PdfExtractionError, match="Failed to open"):
        extractor.extract(path)


def test_empty_text_pdf_raises(extractor: PypdfExtractor, tmp_path: Path) -> None:
    # Valid PDF structure with no text operators.
    empty = tmp_path / "blank.pdf"
    empty.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n190\n%%EOF\n"
    )
    with pytest.raises(EmptyPdfError):
        extractor.extract(empty)
