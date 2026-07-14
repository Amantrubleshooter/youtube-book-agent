"""Tests for script checkpoint resume and video part planning."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from youtube_book_agent.domain.value_objects import (
    ChapterNarration,
    ScriptDocument,
    ScriptSections,
    SeoPackage,
)
from youtube_book_agent.infrastructure.llm import LlmError, LlmScriptGenerator
from youtube_book_agent.infrastructure.llm.client import LlmUnavailableError
from youtube_book_agent.infrastructure.video.part_splitter import (
    chapter_groups,
    plan_part_timings,
)
from youtube_book_agent.domain.value_objects import TextChunk


def _pdf_text() -> str:
    return (
        "Chapter 1 One. Friends meet on a terrace and talk about love.\n"
        "Chapter 2 Two. Old memories return and change the mood.\n"
        "Chapter 3 Three. Years later the same people meet again.\n"
        "Chapter 4 Four. Unexpected choices push them apart.\n"
        "Chapter 5 Five. A road trip begins with quiet hope.\n"
        "Chapter 6 Six. Conflict rises before honesty wins."
    )


def _frame() -> str:
    return json.dumps(
        {
            "hook": "Welcome to this audiobook journey through every chapter.",
            "introduction": "We walk the whole book, chapter by chapter.",
            "conclusion": "That is how the journey closes for these friends.",
            "call_to_action": "Like and subscribe for more audiobook stories.",
        }
    )


def _batch(numbers: list[int]) -> str:
    return json.dumps(
        {
            "chapters": [
                {
                    "number": n,
                    "title": f"Title {n}",
                    "narration": (
                        f"And from here the story moves into chapter {n}, "
                        "where hearts and roads tangle into meaning for listeners."
                    ),
                }
                for n in numbers
            ]
        }
    )


class _SequencedFailLlm:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = responses
        self._index = 0

    @property
    def provider_name(self) -> str:
        return "fake-fail"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        item = self.responses[self._index]
        self._index += 1
        if isinstance(item, Exception):
            raise item
        return item


def test_script_checkpoint_survives_quota_and_resumes(tmp_path: Path) -> None:
    ckpt = tmp_path / "script.partial.json"
    chunks = [
        TextChunk(index=0, text="x", token_estimate=1, start_char=0, end_char=1)
    ]

    first = _SequencedFailLlm(
        [
            _frame(),
            _batch([1, 2, 3]),
            LlmUnavailableError("gemini temporarily unavailable (429)"),
        ]
    )
    with pytest.raises(LlmUnavailableError):
        LlmScriptGenerator(first, chapter_batch_size=3).generate(
            book_title="Road Trip",
            chunks=chunks,
            full_text=_pdf_text(),
            checkpoint_path=ckpt,
        )

    assert ckpt.is_file()
    saved = json.loads(ckpt.read_text(encoding="utf-8"))
    assert saved["next_chapter_index"] == 3
    assert len(saved["chapters"]) == 3
    assert saved["frame"]["hook"]

    second = _SequencedFailLlm([_batch([4, 5, 6])])
    doc = LlmScriptGenerator(second, chapter_batch_size=3).generate(
        book_title="Road Trip",
        chunks=chunks,
        full_text=_pdf_text(),
        checkpoint_path=ckpt,
    )
    assert len(doc.sections.chapters) == 6
    assert [c.number for c in doc.sections.chapters] == [1, 2, 3, 4, 5, 6]
    assert second._index == 1  # only remaining batch


def test_chapter_groups_and_part_timings() -> None:
    chapters = tuple(
        ChapterNarration(number=i, title=f"C{i}", narration="word " * 40)
        for i in range(1, 11)
    )
    groups = chapter_groups(chapters, chapters_per_part=5)
    assert len(groups) == 2
    script = ScriptDocument(
        book_title="Demo Book",
        sections=ScriptSections(
            hook="hook words here now",
            introduction="intro words here now more",
            conclusion="end words",
            call_to_action="subscribe please now",
            chapters=chapters,
        ),
        word_count=400,
    )
    parts = plan_part_timings(script, total_duration=100.0, chapters_per_part=5)
    assert len(parts) == 2
    assert parts[0][0] == 0.0
    assert abs(sum(p[1] for p in parts) - 100.0) < 1.5
