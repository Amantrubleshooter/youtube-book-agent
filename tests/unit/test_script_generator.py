"""Unit tests for LlmScriptGenerator (chapter-wise audiobook scripts)."""

from __future__ import annotations

import json

import pytest

from youtube_book_agent.domain.ports import ScriptGenerator
from youtube_book_agent.domain.value_objects import TextChunk
from youtube_book_agent.infrastructure.llm import LlmError, LlmScriptGenerator


def _sample_chunks() -> list[TextChunk]:
    return [
        TextChunk(
            index=0,
            text="Habits compound. Small changes create remarkable results over time.",
            token_estimate=20,
            start_char=0,
            end_char=70,
        ),
        TextChunk(
            index=1,
            text="Identity-based habits beat outcome-based goals for lasting change.",
            token_estimate=18,
            start_char=71,
            end_char=140,
        ),
    ]


def _pdf_full_text() -> str:
    return (
        "Author note.\n\n"
        "Chapter 1 The Terrace. Friends meet and talk about love. "
        "They share old memories from childhood.\n"
        "Chapter 2 The Past. Without destruction there is no creation. "
        "Old wounds open again for both of them.\n"
        "Chapter 3 Five Years Later. Life looks different now and choices return.\n"
        "Chapter 4 Unexpected Love. Love enters when least expected."
    )


def _valid_chapter_script_json() -> str:
    return json.dumps(
        {
            "hook": "What if one percent better every day could change your life?",
            "introduction": "Today we walk through Atomic Habits chapter by chapter.",
            "chapters": [
                {
                    "number": 1,
                    "title": "The Surprising Power of Atomic Habits",
                    "narration": (
                        "This opening chapter explains why tiny habits compound. "
                        "The narrator shows how small daily actions create remarkable results."
                    ),
                },
                {
                    "number": 2,
                    "title": "How Your Habits Shape Your Identity",
                    "narration": (
                        "Here the book shifts from outcomes to identity. "
                        "Becoming the type of person who does the habit matters most."
                    ),
                },
                {
                    "number": 3,
                    "title": "How to Build Better Habits in Four Simple Steps",
                    "narration": (
                        "Cue, craving, response, and reward form the habit loop. "
                        "Each step becomes a practical lever for change."
                    ),
                },
            ],
            "conclusion": "Mastery is the quiet power of showing up daily.",
            "call_to_action": "If this chapter walkthrough helped, like and subscribe.",
        }
    )


def _legacy_script_json(**overrides: str) -> str:
    payload = {
        "hook": "What if one percent better every day could change your life?",
        "introduction": "Today we unpack Atomic Habits and why tiny systems beat big goals.",
        "main_lessons": "First, habits are the compound interest of self improvement. "
        "Second, identity shapes behavior more than motivation alone. "
        "Third, environment design makes good habits obvious and bad habits invisible.",
        "practical_examples": "Put your running shoes by the door. Prep tomorrow's lunch tonight. "
        "Delete the social app that steals your evenings.",
        "conclusion": "Mastery is not a finish line. It is the quiet power of showing up daily.",
        "call_to_action": "If this helped, like the video, subscribe, and comment your one habit.",
    }
    payload.update(overrides)
    return json.dumps(payload)


class _FakeLlm:
    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    @property
    def provider_name(self) -> str:
        return "fake"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        self.prompts.append(prompt)
        return self.response


class _SequencedLlm:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.prompts: list[str] = []
        self._index = 0

    @property
    def provider_name(self) -> str:
        return "fake-seq"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        self.prompts.append(prompt)
        response = self.responses[min(self._index, len(self.responses) - 1)]
        self._index += 1
        return response


def test_script_generator_satisfies_protocol() -> None:
    gen: ScriptGenerator = LlmScriptGenerator(_FakeLlm(_valid_chapter_script_json()))
    assert isinstance(gen, ScriptGenerator)


def test_generate_returns_chapter_wise_script() -> None:
    llm = _FakeLlm(_valid_chapter_script_json())
    gen = LlmScriptGenerator(llm)
    doc = gen.generate(book_title="Atomic Habits", chunks=_sample_chunks())

    assert doc.book_title == "Atomic Habits"
    assert len(doc.sections.chapters) == 3
    narration = doc.sections.as_narration()
    assert "Chapter 1." in narration
    assert doc.word_count > 50
    assert "audiobook" in llm.prompts[0].lower() or "chapter" in llm.prompts[0].lower()


def test_generate_full_text_walks_all_pdf_chapters() -> None:
    frame = json.dumps(
        {
            "hook": "Welcome to this audiobook journey.",
            "introduction": "We will walk through every chapter of this love story.",
            "conclusion": "And that is how their journey ends.",
            "call_to_action": "Like and subscribe for more audiobook stories.",
        }
    )
    batch1 = json.dumps(
        {
            "chapters": [
                {
                    "number": 1,
                    "title": "The Terrace",
                    "narration": "And so our story begins on the terrace where friendship turns into something deeper.",
                },
                {
                    "number": 2,
                    "title": "The Past",
                    "narration": "And from here, the story moves into the past, where old wounds quietly return.",
                },
                {
                    "number": 3,
                    "title": "Five Years Later",
                    "narration": "Years later, life looks different, but unfinished feelings still wait.",
                },
            ]
        }
    )
    batch2 = json.dumps(
        {
            "chapters": [
                {
                    "number": 4,
                    "title": "Unexpected Love",
                    "narration": "And now love enters again when nobody expects it, changing every plan.",
                }
            ]
        }
    )
    llm = _SequencedLlm([frame, batch1, batch2])
    gen = LlmScriptGenerator(llm, chapter_batch_size=3)
    doc = gen.generate(
        book_title="We are there for each other",
        chunks=_sample_chunks(),
        full_text=_pdf_full_text(),
        target_minutes=8,
    )
    assert len(doc.sections.chapters) == 4
    assert [c.number for c in doc.sections.chapters] == [1, 2, 3, 4]
    assert "And now, chapter 2." in doc.sections.as_narration()
    assert llm._index >= 3  # frame + 2 batches


def test_generate_accepts_legacy_format() -> None:
    gen = LlmScriptGenerator(_FakeLlm(_legacy_script_json()))
    doc = gen.generate(book_title="Atomic Habits", chunks=_sample_chunks())
    assert not doc.sections.chapters
    assert doc.sections.main_lessons


def test_generate_accepts_fenced_json() -> None:
    fenced = "Here you go:\n```json\n" + _valid_chapter_script_json() + "\n```\n"
    gen = LlmScriptGenerator(_FakeLlm(fenced))
    doc = gen.generate(book_title="Atomic Habits", chunks=_sample_chunks())
    assert doc.sections.introduction


def test_generate_rejects_empty_title() -> None:
    gen = LlmScriptGenerator(_FakeLlm(_valid_chapter_script_json()))
    with pytest.raises(ValueError, match="book_title"):
        gen.generate(book_title="  ", chunks=_sample_chunks())


def test_generate_rejects_empty_chunks() -> None:
    gen = LlmScriptGenerator(_FakeLlm(_valid_chapter_script_json()))
    with pytest.raises(ValueError, match="chunks"):
        gen.generate(book_title="X", chunks=[])


def test_generate_rejects_missing_section_keys() -> None:
    bad = json.dumps({"hook": "Hi", "introduction": "Yo"})
    gen = LlmScriptGenerator(_FakeLlm(bad))
    with pytest.raises(LlmError, match="conclusion|missing|chapter"):
        gen.generate(book_title="X", chunks=_sample_chunks())


def test_generate_rejects_invalid_json() -> None:
    gen = LlmScriptGenerator(_FakeLlm("not json at all"))
    with pytest.raises(LlmError, match="JSON"):
        gen.generate(book_title="X", chunks=_sample_chunks())


def test_narration_joins_chapters() -> None:
    gen = LlmScriptGenerator(_FakeLlm(_valid_chapter_script_json()))
    doc = gen.generate(book_title="Atomic Habits", chunks=_sample_chunks())
    narration = doc.sections.as_narration()
    assert doc.sections.hook in narration
    assert doc.sections.call_to_action in narration
