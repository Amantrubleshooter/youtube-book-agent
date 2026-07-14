"""Unit tests for PillowThumbnailGenerator."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from youtube_book_agent.domain.ports import ThumbnailGenerator
from youtube_book_agent.infrastructure.thumbnail import (
    PillowThumbnailGenerator,
    ThumbnailTemplateError,
)


def test_satisfies_protocol() -> None:
    gen = PillowThumbnailGenerator(template="default")
    assert isinstance(gen, ThumbnailGenerator)


def test_generate_png(tmp_path: Path) -> None:
    out = tmp_path / "thumb.png"
    gen = PillowThumbnailGenerator(template="default", width=1280, height=720)
    result = gen.generate(
        title="The Tiny Habits That Change Everything",
        book_title="Atomic Habits",
        output_path=out,
    )
    assert result == out
    assert out.is_file()
    with Image.open(out) as image:
        assert image.size == (1280, 720)
        assert image.mode == "RGB"


def test_generate_jpeg(tmp_path: Path) -> None:
    out = tmp_path / "thumb.jpg"
    gen = PillowThumbnailGenerator(template="midnight")
    gen.generate(title="Focus Deeply", book_title="Deep Work", output_path=out)
    assert out.is_file()
    with Image.open(out) as image:
        assert image.format == "JPEG"


def test_unknown_template_raises() -> None:
    with pytest.raises(ThumbnailTemplateError, match="Unknown"):
        PillowThumbnailGenerator(template="neon-disco")


def test_empty_title_raises(tmp_path: Path) -> None:
    gen = PillowThumbnailGenerator()
    with pytest.raises(ValueError, match="title"):
        gen.generate(title="  ", book_title="X", output_path=tmp_path / "t.png")


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    gen = PillowThumbnailGenerator()
    with pytest.raises(ValueError, match="extension"):
        gen.generate(title="Hello", book_title="Book", output_path=tmp_path / "t.gif")


def test_available_templates_include_defaults() -> None:
    gen = PillowThumbnailGenerator()
    assert "default" in gen.available_templates
    assert "midnight" in gen.available_templates
    assert "forest" in gen.available_templates


def test_long_title_is_wrapped(tmp_path: Path) -> None:
    out = tmp_path / "long.png"
    gen = PillowThumbnailGenerator(width=1280, height=720)
    gen.generate(
        title=(
            "How One Simple Daily System Can Quietly Transform Your Work, "
            "Health, Relationships, and Long-Term Success"
        ),
        book_title="Atomic Habits",
        output_path=out,
    )
    assert out.stat().st_size > 1_000
