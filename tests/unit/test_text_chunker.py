"""Unit tests for OverlappingTextChunker."""

from __future__ import annotations

import pytest

from youtube_book_agent.domain.ports import TextChunker
from youtube_book_agent.infrastructure.text import OverlappingTextChunker


@pytest.fixture
def chunker() -> OverlappingTextChunker:
    return OverlappingTextChunker(max_chars=120, overlap_chars=20, chars_per_token=4.0)


def test_chunker_satisfies_protocol(chunker: OverlappingTextChunker) -> None:
    assert isinstance(chunker, TextChunker)


def test_rejects_empty_text(chunker: OverlappingTextChunker) -> None:
    with pytest.raises(ValueError, match="empty"):
        chunker.chunk("   ")


def test_invalid_construction_params() -> None:
    with pytest.raises(ValueError):
        OverlappingTextChunker(max_chars=20)
    with pytest.raises(ValueError):
        OverlappingTextChunker(max_chars=100, overlap_chars=100)


def test_short_text_is_single_chunk(chunker: OverlappingTextChunker) -> None:
    text = "A short paragraph about habits."
    chunks = chunker.chunk(text)
    assert len(chunks) == 1
    assert chunks[0].index == 0
    assert chunks[0].text == text
    assert chunks[0].start_char == 0
    assert chunks[0].end_char == len(text)
    assert chunks[0].token_estimate >= 1


def test_paragraphs_pack_and_split(chunker: OverlappingTextChunker) -> None:
    paragraphs = [
        "Alpha paragraph discusses the first idea in some detail here.",
        "Bravo paragraph continues with another distinct concept for readers.",
        "Charlie paragraph wraps the section with a practical takeaway note.",
        "Delta paragraph adds one more block so packing must create multiple chunks.",
    ]
    text = "\n\n".join(paragraphs)
    chunks = chunker.chunk(text)
    assert len(chunks) >= 2
    assert chunks[0].index == 0
    assert chunks[-1].index == len(chunks) - 1
    for chunk in chunks:
        assert len(chunk.text) <= 120 + 20 + 5


def test_overlap_prefixes_subsequent_chunks() -> None:
    chunker = OverlappingTextChunker(max_chars=80, overlap_chars=25)
    p1 = "One " * 15
    p2 = "Two " * 15
    p3 = "Three " * 12
    text = f"{p1.strip()}\n\n{p2.strip()}\n\n{p3.strip()}"
    chunks = chunker.chunk(text)
    assert len(chunks) >= 2
    # Overlap joins prior context to the new window with a paragraph break.
    assert "\n\n" in chunks[1].text
    core = chunks[1].text.split("\n\n")[-1]
    assert core in text


def test_offsets_are_ordered_and_within_text(chunker: OverlappingTextChunker) -> None:
    text = "\n\n".join(
        [
            "First block of content about systems and habits for daily life.",
            "Second block explains feedback loops and measurement of progress.",
            "Third block closes with examples that a creator can narrate on video.",
        ]
    )
    chunks = chunker.chunk(text)
    previous_start = -1
    for chunk in chunks:
        assert 0 <= chunk.start_char <= chunk.end_char <= len(text)
        assert chunk.start_char >= previous_start
        previous_start = chunk.start_char
        # Core window (without overlap) appears in the source text.
        core = chunk.text.split("\n\n")[-1]
        assert core in text


def test_oversized_sentence_is_hard_split() -> None:
    chunker = OverlappingTextChunker(max_chars=100, overlap_chars=10)
    long_word_run = "word " * 80  # no paragraph breaks, few sentence ends
    chunks = chunker.chunk(long_word_run.strip())
    assert len(chunks) >= 2
    assert all(len(c.text) <= 100 + 10 + 5 for c in chunks)
