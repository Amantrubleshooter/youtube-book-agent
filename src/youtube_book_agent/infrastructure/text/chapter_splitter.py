"""Split cleaned book text into chapter sections for audiobook scripting."""

from __future__ import annotations

import re
from dataclasses import dataclass

_CHAPTER_MARK = re.compile(r"(?i)\bChapter\s+(\d+)\b")


@dataclass(frozen=True, slots=True)
class SourceChapter:
    """One chapter extracted from PDF/cleaned source text."""

    number: int
    title: str
    text: str
    start_char: int
    end_char: int


def split_into_chapters(text: str) -> list[SourceChapter]:
    """Detect ``Chapter N`` markers and return ordered chapter bodies.

    Markers may appear mid-paragraph after PDF cleaning, so we search the full
    text rather than requiring line-start headings.
    """
    if not text or not text.strip():
        return []

    matches = list(_CHAPTER_MARK.finditer(text))
    if not matches:
        return []

    # Keep the first occurrence of each chapter number in order.
    first_by_number: dict[int, re.Match[str]] = {}
    for match in matches:
        number = int(match.group(1))
        if number not in first_by_number:
            first_by_number[number] = match

    ordered = sorted(first_by_number.items(), key=lambda item: item[1].start())
    chapters: list[SourceChapter] = []
    for index, (number, match) in enumerate(ordered):
        start = match.start()
        end = ordered[index + 1][1].start() if index + 1 < len(ordered) else len(text)
        body = text[start:end].strip()
        if not body:
            continue
        title = _chapter_title(body, number)
        chapters.append(
            SourceChapter(
                number=number,
                title=title,
                text=body,
                start_char=start,
                end_char=end,
            )
        )
    return chapters


def _chapter_title(body: str, number: int) -> str:
    """Derive a short spoken title from the chapter opening line."""
    first_line = body.split("\n", 1)[0].strip()
    # Strip leading "Chapter N" and common separators.
    rest = re.sub(rf"(?i)^Chapter\s+{number}\b[\s:.\-–—]*", "", first_line).strip()
    if not rest:
        return f"Chapter {number}"
    # Keep a short phrase suitable for narration.
    rest = re.split(r"(?<=[.!?])\s+", rest, maxsplit=1)[0].strip()
    if len(rest) > 90:
        rest = rest[:87].rstrip() + "…"
    return rest or f"Chapter {number}"
