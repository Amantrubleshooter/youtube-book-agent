"""Context-preserving text chunking for LLM script generation."""

from __future__ import annotations

import logging
import re

from youtube_book_agent.domain.value_objects import TextChunk

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


class OverlappingTextChunker:
    """Split cleaned text into overlapping chunks that prefer paragraph boundaries.

    Strategy:
    1. Split on blank-line paragraphs.
    2. Pack paragraphs until ``max_chars``.
    3. Oversized paragraphs split on sentence boundaries, then on whitespace.
    4. Each new chunk (after the first) is prefixed with up to ``overlap_chars``
       of trailing context from the previous chunk.

    ``start_char`` / ``end_char`` refer to the chunk's *new* content window in the
    original text (overlap prefix is contextual and may repeat prior characters).
    """

    def __init__(
        self,
        *,
        max_chars: int = 3_000,
        overlap_chars: int = 300,
        chars_per_token: float = 4.0,
    ) -> None:
        if max_chars < 40:
            raise ValueError("max_chars must be >= 40")
        if overlap_chars < 0:
            raise ValueError("overlap_chars must be >= 0")
        if overlap_chars >= max_chars:
            raise ValueError("overlap_chars must be < max_chars")
        if chars_per_token <= 0:
            raise ValueError("chars_per_token must be > 0")
        self._max_chars = max_chars
        self._overlap_chars = overlap_chars
        self._chars_per_token = chars_per_token

    def chunk(self, text: str) -> list[TextChunk]:
        if not text or not text.strip():
            raise ValueError("Cannot chunk empty text")

        pieces = self._to_pieces(text)
        windows = self._pack_pieces(pieces)
        if not windows:
            raise ValueError("Chunking produced no content")

        chunks: list[TextChunk] = []
        search_from = 0
        previous_text = ""

        for index, window_text in enumerate(windows):
            start = text.find(window_text, search_from)
            if start < 0:
                start = text.find(window_text)
            if start < 0:
                start = search_from
            end = start + len(window_text)
            search_from = max(search_from, end)

            body = window_text
            if index > 0 and self._overlap_chars > 0 and previous_text:
                overlap = self._overlap_prefix(previous_text)
                if overlap:
                    body = f"{overlap}\n\n{window_text}"

            chunks.append(
                TextChunk(
                    index=index,
                    text=body,
                    token_estimate=self._estimate_tokens(body),
                    start_char=start,
                    end_char=end,
                )
            )
            previous_text = window_text

        logger.debug(
            "Chunked text into %s chunks (max_chars=%s, overlap=%s)",
            len(chunks),
            self._max_chars,
            self._overlap_chars,
        )
        return chunks

    def _estimate_tokens(self, text: str) -> int:
        return max(1, int(round(len(text) / self._chars_per_token)))

    def _overlap_prefix(self, previous_text: str) -> str:
        overlap = previous_text[-self._overlap_chars :]
        cut = overlap.find(" ")
        if 0 <= cut < len(overlap) - 1:
            overlap = overlap[cut + 1 :]
        return overlap.strip()

    def _to_pieces(self, text: str) -> list[str]:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        pieces: list[str] = []
        for paragraph in paragraphs:
            if len(paragraph) <= self._max_chars:
                pieces.append(paragraph)
            else:
                pieces.extend(self._split_long(paragraph))
        return pieces

    def _split_long(self, text: str) -> list[str]:
        sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
        if not sentences:
            return self._hard_split(text)

        pieces: list[str] = []
        for sentence in sentences:
            if len(sentence) <= self._max_chars:
                pieces.append(sentence)
            else:
                pieces.extend(self._hard_split(sentence))
        return pieces

    def _hard_split(self, text: str) -> list[str]:
        pieces: list[str] = []
        offset = 0
        length = len(text)
        while offset < length:
            end = min(offset + self._max_chars, length)
            if end < length:
                window = text[offset:end]
                break_at = window.rfind(" ")
                if break_at >= self._max_chars // 2:
                    end = offset + break_at
            piece = text[offset:end].strip()
            if piece:
                pieces.append(piece)
            offset = end if end > offset else offset + self._max_chars
        return pieces

    def _pack_pieces(self, pieces: list[str]) -> list[str]:
        windows: list[str] = []
        current: list[str] = []
        current_len = 0

        def flush() -> None:
            nonlocal current, current_len
            if current:
                windows.append("\n\n".join(current))
                current = []
                current_len = 0

        for piece in pieces:
            sep = 2 if current else 0
            if current and current_len + sep + len(piece) > self._max_chars:
                flush()
            if len(piece) > self._max_chars and not current:
                windows.extend(self._hard_split(piece))
                continue
            current.append(piece)
            current_len += sep + len(piece)
        flush()
        return windows
