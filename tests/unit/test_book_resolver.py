"""Unit tests for LlmBookResolver."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.domain.ports import BookResolver
from youtube_book_agent.domain.value_objects import BookInput
from youtube_book_agent.infrastructure.llm import LlmBookResolver, LlmError, LlmUnavailableError


class _FakeLlm:
    def __init__(self, text: str = "Core thesis...\n\nKey lessons...") -> None:
        self.text = text
        self.calls: list[tuple[str, str | None]] = []

    @property
    def provider_name(self) -> str:
        return "fake"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        self.calls.append((prompt, system))
        return self.text


class _FailingLlm:
    @property
    def provider_name(self) -> str:
        return "failing"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        raise LlmUnavailableError("offline")


def test_resolver_satisfies_protocol() -> None:
    resolver: BookResolver = LlmBookResolver(_FakeLlm())
    assert isinstance(resolver, BookResolver)


def test_resolve_title_returns_source_document() -> None:
    llm = _FakeLlm("A solid brief about Atomic Habits with lessons and examples.")
    resolver = LlmBookResolver(llm)
    doc = resolver.resolve(BookInput.from_title("Atomic Habits"))

    assert doc.title == "Atomic Habits"
    assert doc.origin == "llm_summary"
    assert "Atomic Habits" in llm.calls[0][0]
    assert llm.calls[0][1] is not None
    assert "lessons" in doc.text.lower() or "brief" in doc.text.lower()


def test_resolve_rejects_pdf_input() -> None:
    resolver = LlmBookResolver(_FakeLlm())
    with pytest.raises(ValueError, match="PdfExtractor"):
        resolver.resolve(BookInput.from_pdf(Path("book.pdf")))


def test_resolve_propagates_llm_errors() -> None:
    resolver = LlmBookResolver(_FailingLlm())
    with pytest.raises(LlmUnavailableError):
        resolver.resolve(BookInput.from_title("Deep Work"))


def test_resolve_rejects_empty_llm_text() -> None:
    resolver = LlmBookResolver(_FakeLlm("   "))
    with pytest.raises(LlmError, match="empty brief"):
        resolver.resolve(BookInput.from_title("X"))
