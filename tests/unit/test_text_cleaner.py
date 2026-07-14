"""Unit tests for BasicTextCleaner."""

from __future__ import annotations

import pytest

from youtube_book_agent.domain.ports import TextCleaner
from youtube_book_agent.domain.value_objects import SourceDocument
from youtube_book_agent.infrastructure.text import BasicTextCleaner


@pytest.fixture
def cleaner() -> BasicTextCleaner:
    return BasicTextCleaner()


def test_cleaner_satisfies_protocol(cleaner: BasicTextCleaner) -> None:
    assert isinstance(cleaner, TextCleaner)


def test_repairs_hyphenated_line_breaks(cleaner: BasicTextCleaner) -> None:
    doc = SourceDocument(
        title="Test",
        text="This is an exam-\nple of hyphenation.",
        origin="pdf",
        page_count=1,
    )
    cleaned = cleaner.clean(doc)
    assert "example" in cleaned.text
    assert "exam-\nple" not in cleaned.text


def test_removes_page_number_lines(cleaner: BasicTextCleaner) -> None:
    doc = SourceDocument(
        title="Test",
        text="First paragraph.\n\n42\n\nSecond paragraph.\nPage 3\n",
        origin="pdf",
    )
    cleaned = cleaner.clean(doc)
    assert "First paragraph." in cleaned.text
    assert "Second paragraph." in cleaned.text
    assert "\n42\n" not in cleaned.text
    assert "Page 3" not in cleaned.text


def test_collapses_soft_wrapped_lines_into_paragraphs(cleaner: BasicTextCleaner) -> None:
    doc = SourceDocument(
        title="Test",
        text="Line one continues\non the next line.\n\nNew paragraph here.",
        origin="pdf",
    )
    cleaned = cleaner.clean(doc)
    assert "Line one continues on the next line." in cleaned.text
    assert "New paragraph here." in cleaned.text
    assert cleaned.text.count("\n\n") == 1


def test_preserves_metadata(cleaner: BasicTextCleaner) -> None:
    doc = SourceDocument(title=" Deep Work ", text="Focus matters.", origin="pdf", page_count=9)
    cleaned = cleaner.clean(doc)
    assert cleaned.title == "Deep Work"
    assert cleaned.origin == "pdf"
    assert cleaned.page_count == 9


def test_empty_document_raises(cleaner: BasicTextCleaner) -> None:
    with pytest.raises(ValueError, match="empty"):
        cleaner.clean(SourceDocument(title="X", text="   ", origin="pdf"))
