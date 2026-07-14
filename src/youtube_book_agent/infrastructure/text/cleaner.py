"""Clean and normalize book source text for downstream chunking/scripting."""

from __future__ import annotations

import logging
import re
import unicodedata

from youtube_book_agent.domain.value_objects import SourceDocument

logger = logging.getLogger(__name__)

# Join words split by hyphen + line break: "exam-\nple" -> "example"
_HYPHEN_LINEBREAK = re.compile(r"(\w)-\n(\w)")
# Page-number-only lines (common headers/footers)
_PAGE_NUMBER_LINE = re.compile(r"^\s*(?:page\s+)?\d{1,4}\s*$", re.IGNORECASE)
# Runs of 3+ blank lines -> two newlines (paragraph break)
_MULTI_BLANK = re.compile(r"\n{3,}")
# Spaces/tabs runs
_MULTI_SPACE = re.compile(r"[ \t]{2,}")


class BasicTextCleaner:
    """Normalize extracted or LLM-generated source text.

    Operations (in order):
    1. Unicode NFKC normalization
    2. Normalize newlines to ``\\n``
    3. Repair hyphenated line breaks
    4. Drop page-number-only lines
    5. Collapse whitespace while preserving paragraphs
    """

    def clean(self, document: SourceDocument) -> SourceDocument:
        if not document.text or not document.text.strip():
            raise ValueError("Cannot clean an empty document")

        cleaned = self._clean_text(document.text)
        if not cleaned:
            raise ValueError("Cleaning removed all content from document")

        logger.debug(
            "Cleaned text for %r: %s -> %s chars",
            document.title,
            len(document.text),
            len(cleaned),
        )
        return SourceDocument(
            title=document.title.strip() or document.title,
            text=cleaned,
            origin=document.origin,
            page_count=document.page_count,
        )

    def _clean_text(self, text: str) -> str:
        text = unicodedata.normalize("NFKC", text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = text.replace("\f", "\n")
        text = text.replace("\u00a0", " ")
        text = _HYPHEN_LINEBREAK.sub(r"\1\2", text)

        lines: list[str] = []
        for line in text.split("\n"):
            stripped = line.strip()
            if _PAGE_NUMBER_LINE.match(stripped):
                continue
            # Soft-wrap lines inside a paragraph become spaces later via join rules.
            lines.append(stripped)

        # Re-join: empty line marks paragraph boundary; consecutive non-empty lines
        # within a paragraph are joined with spaces (typical PDF extraction).
        paragraphs: list[str] = []
        buffer: list[str] = []
        for line in lines:
            if line:
                buffer.append(line)
            else:
                if buffer:
                    paragraphs.append(_MULTI_SPACE.sub(" ", " ".join(buffer)).strip())
                    buffer.clear()
        if buffer:
            paragraphs.append(_MULTI_SPACE.sub(" ", " ".join(buffer)).strip())

        result = "\n\n".join(p for p in paragraphs if p)
        return _MULTI_BLANK.sub("\n\n", result).strip()
