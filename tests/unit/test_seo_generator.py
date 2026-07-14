"""Unit tests for LlmSeoGenerator."""

from __future__ import annotations

import json

import pytest

from youtube_book_agent.domain.ports import SeoGenerator
from youtube_book_agent.domain.value_objects import ScriptDocument, ScriptSections
from youtube_book_agent.infrastructure.llm import LlmError, LlmSeoGenerator


def _script() -> ScriptDocument:
    sections = ScriptSections(
        hook="What if tiny habits could reshape your future?",
        introduction="Today we explore Atomic Habits and practical systems.",
        main_lessons="Identity, environment, and consistency drive lasting change.",
        practical_examples="Put books on your pillow. Prep gym clothes at night.",
        conclusion="Small steps compound into remarkable results.",
        call_to_action="Like, subscribe, and share your one habit below.",
    )
    return ScriptDocument(
        book_title="Atomic Habits",
        sections=sections,
        word_count=len(sections.as_narration().split()),
    )


def _valid_seo_json(**overrides: object) -> str:
    payload: dict[str, object] = {
        "title": "Atomic Habits Summary: Tiny Changes, Big Results",
        "description": (
            "A practical breakdown of Atomic Habits.\n\n"
            "Learn identity-based habits, environment design, and consistency.\n\n"
            "Subscribe for more book summaries."
        ),
        "tags": [
            "atomic habits",
            "book summary",
            "self improvement",
            "james clear",
            "habits",
        ],
        "hashtags": ["AtomicHabits", "BookSummary", "SelfImprovement"],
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


def test_satisfies_protocol() -> None:
    gen: SeoGenerator = LlmSeoGenerator(_FakeLlm(_valid_seo_json()))
    assert isinstance(gen, SeoGenerator)


def test_generate_seo_package() -> None:
    llm = _FakeLlm(_valid_seo_json())
    gen = LlmSeoGenerator(llm)
    seo = gen.generate(book_title="Atomic Habits", script=_script())
    assert len(seo.title) <= 100
    assert "Atomic" in seo.title or "habit" in seo.title.lower()
    assert "Subscribe" in seo.description or "summary" in seo.description.lower()
    assert "atomic habits" in {t.lower() for t in seo.tags}
    assert "AtomicHabits" in seo.hashtags
    assert "Atomic Habits" in llm.prompts[0]


def test_trims_overlong_title() -> None:
    long_title = "X" * 140
    gen = LlmSeoGenerator(_FakeLlm(_valid_seo_json(title=long_title)))
    seo = gen.generate(book_title="Atomic Habits", script=_script())
    assert len(seo.title) <= 100


def test_defaults_when_tags_missing() -> None:
    gen = LlmSeoGenerator(
        _FakeLlm(
            _valid_seo_json(tags=[], hashtags=[])
        )
    )
    seo = gen.generate(book_title="Deep Work", script=_script())
    assert seo.tags
    assert seo.hashtags


def test_rejects_empty_book_title() -> None:
    gen = LlmSeoGenerator(_FakeLlm(_valid_seo_json()))
    with pytest.raises(ValueError, match="book_title"):
        gen.generate(book_title="  ", script=_script())


def test_rejects_invalid_json() -> None:
    gen = LlmSeoGenerator(_FakeLlm("not-json"))
    with pytest.raises(LlmError, match="JSON"):
        gen.generate(book_title="X", script=_script())


def test_rejects_missing_description() -> None:
    gen = LlmSeoGenerator(_FakeLlm(_valid_seo_json(description="")))
    with pytest.raises(LlmError, match="description"):
        gen.generate(book_title="X", script=_script())
