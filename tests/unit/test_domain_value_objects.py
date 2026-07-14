"""Unit tests for domain value objects."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.domain.value_objects import (
    BookInput,
    JobArtifacts,
    ScriptSections,
    SeoPackage,
)


def test_book_input_from_pdf() -> None:
    path = Path("books/sample.pdf")
    book = BookInput.from_pdf(path)
    assert book.input_type == "pdf"
    assert book.pdf_path == path
    assert book.display_name == "sample"


def test_book_input_from_title() -> None:
    book = BookInput.from_title("  Atomic Habits  ")
    assert book.input_type == "title"
    assert book.title == "Atomic Habits"
    assert book.display_name == "Atomic Habits"


def test_book_input_rejects_invalid_combinations() -> None:
    with pytest.raises(ValueError):
        BookInput(input_type="pdf", pdf_path=None)
    with pytest.raises(ValueError):
        BookInput(input_type="title", title="")
    with pytest.raises(ValueError):
        BookInput(input_type="pdf", pdf_path=Path("a.pdf"), title="x")


def test_script_sections_as_narration() -> None:
    sections = ScriptSections(
        hook="Hook",
        introduction="Intro",
        main_lessons="Lessons",
        practical_examples="Examples",
        conclusion="End",
        call_to_action="Subscribe",
    )
    narration = sections.as_narration()
    assert narration.startswith("Hook")
    assert "Subscribe" in narration
    assert narration.count("\n\n") == 5


def test_seo_package_validates_title() -> None:
    with pytest.raises(ValueError, match="empty"):
        SeoPackage(title="   ", description="desc")
    with pytest.raises(ValueError, match="100"):
        SeoPackage(title="x" * 101, description="desc")


def test_job_artifacts_with_updates(tmp_path: Path) -> None:
    artifacts = JobArtifacts(workspace_dir=tmp_path)
    audio = tmp_path / "audio.wav"
    updated = artifacts.with_updates(audio_path=audio, youtube_video_id="abc123")
    assert updated.audio_path == audio
    assert updated.youtube_video_id == "abc123"
    assert artifacts.audio_path is None
