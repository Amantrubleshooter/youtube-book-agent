"""Tests for chapter splitting from cleaned PDF text."""

from __future__ import annotations

from youtube_book_agent.infrastructure.text.chapter_splitter import split_into_chapters


def test_split_detects_inline_chapter_markers() -> None:
    text = (
        "Preface here.\n\n"
        "Chapter 1 15 Nov 2018, Terrace Meeting. Friends meet on the terrace. "
        "They talk for a long time. "
        "Chapter 2 Without destruction there is no creation. The past returns. "
        "Chapter 3 Five years later. Life has changed for everyone."
    )
    chapters = split_into_chapters(text)
    assert [c.number for c in chapters] == [1, 2, 3]
    assert "Terrace" in chapters[0].title or "15 Nov" in chapters[0].title
    assert "Chapter 2" not in chapters[0].text or chapters[0].text.index("Chapter 1") == 0
    assert chapters[1].text.startswith("Chapter 2")
    assert "Five years" in chapters[2].text


def test_split_keeps_first_occurrence_only() -> None:
    text = "Chapter 1 Start. Later we recall Chapter 1 again. Chapter 2 Continues."
    chapters = split_into_chapters(text)
    assert [c.number for c in chapters] == [1, 2]
    assert "recall Chapter 1 again" in chapters[0].text


def test_split_empty_returns_empty() -> None:
    assert split_into_chapters("") == []
    assert split_into_chapters("No markers here") == []
