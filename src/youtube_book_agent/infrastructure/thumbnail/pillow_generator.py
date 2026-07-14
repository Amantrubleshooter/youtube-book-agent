"""YouTube thumbnail generation with Pillow templates."""

from __future__ import annotations

import logging
import textwrap
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

# YouTube recommended custom thumbnail size.
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720


class ThumbnailError(Exception):
    """Raised when thumbnail generation fails."""


class ThumbnailTemplateError(ThumbnailError):
    """Raised when a template name is unknown or invalid."""


@dataclass(frozen=True, slots=True)
class ThumbnailStyle:
    """Visual parameters for a named template."""

    background: tuple[int, int, int]
    accent: tuple[int, int, int]
    title_color: tuple[int, int, int]
    subtitle_color: tuple[int, int, int]
    badge_text: str = "BOOK SUMMARY"


_TEMPLATES: dict[str, ThumbnailStyle] = {
    "default": ThumbnailStyle(
        background=(18, 24, 38),
        accent=(232, 93, 58),
        title_color=(250, 250, 250),
        subtitle_color=(190, 198, 210),
    ),
    "midnight": ThumbnailStyle(
        background=(8, 12, 28),
        accent=(64, 156, 255),
        title_color=(255, 255, 255),
        subtitle_color=(160, 176, 200),
    ),
    "forest": ThumbnailStyle(
        background=(16, 32, 24),
        accent=(72, 180, 112),
        title_color=(245, 250, 245),
        subtitle_color=(180, 205, 185),
    ),
}


class PillowThumbnailGenerator:
    """ThumbnailGenerator adapter using Pillow and named color templates."""

    def __init__(
        self,
        *,
        template: str = "default",
        width: int = DEFAULT_WIDTH,
        height: int = DEFAULT_HEIGHT,
        font_path: Path | None = None,
    ) -> None:
        if width < 640 or height < 360:
            raise ValueError("Thumbnail size must be at least 640x360")
        self._template_name = template.strip().lower()
        if self._template_name not in _TEMPLATES:
            known = ", ".join(sorted(_TEMPLATES))
            raise ThumbnailTemplateError(
                f"Unknown thumbnail template {template!r}. Known: {known}"
            )
        self._style = _TEMPLATES[self._template_name]
        self._width = width
        self._height = height
        self._font_path = Path(font_path) if font_path else None

    @property
    def available_templates(self) -> tuple[str, ...]:
        return tuple(sorted(_TEMPLATES))

    def generate(self, *, title: str, book_title: str, output_path: Path) -> Path:
        video_title = title.strip()
        book = book_title.strip()
        if not video_title:
            raise ValueError("title must not be empty")
        if not book:
            raise ValueError("book_title must not be empty")

        out = Path(output_path)
        if out.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError(
                f"Unsupported thumbnail extension {out.suffix!r}; use .png or .jpg"
            )

        image = Image.new("RGB", (self._width, self._height), self._style.background)
        draw = ImageDraw.Draw(image)
        self._draw_accent_bar(draw)
        self._draw_badge(draw)
        self._draw_title(draw, video_title)
        self._draw_book_line(draw, book)

        out.parent.mkdir(parents=True, exist_ok=True)
        save_kwargs: dict[str, object] = {}
        if out.suffix.lower() in {".jpg", ".jpeg"}:
            save_kwargs["quality"] = 92
            save_kwargs["optimize"] = True
        try:
            image.save(out, **save_kwargs)
        except OSError as exc:
            raise ThumbnailError(f"Failed to write thumbnail: {out}") from exc

        logger.info(
            "Wrote thumbnail (%s) -> %s",
            self._template_name,
            out,
            extra={"stage": "generate_thumbnail", "job_id": "-"},
        )
        return out

    def _load_font(self, size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
        if self._font_path is not None:
            if not self._font_path.is_file():
                raise ThumbnailError(f"Font file not found: {self._font_path}")
            return ImageFont.truetype(str(self._font_path), size=size)
        # Prefer common system fonts; fall back to Pillow default bitmap font.
        candidates = (
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        )
        for candidate in candidates:
            path = Path(candidate)
            if path.is_file():
                try:
                    return ImageFont.truetype(str(path), size=size)
                except OSError:
                    continue
        return ImageFont.load_default()

    def _draw_accent_bar(self, draw: ImageDraw.ImageDraw) -> None:
        bar_width = max(18, self._width // 48)
        draw.rectangle((0, 0, bar_width, self._height), fill=self._style.accent)
        # Soft bottom accent strip.
        strip_h = max(10, self._height // 36)
        draw.rectangle(
            (0, self._height - strip_h, self._width, self._height),
            fill=self._style.accent,
        )

    def _draw_badge(self, draw: ImageDraw.ImageDraw) -> None:
        font = self._load_font(size=max(22, self._height // 28))
        label = self._style.badge_text
        left = self._width // 16
        top = self._height // 12
        bbox = draw.textbbox((left, top), label, font=font)
        pad_x, pad_y = 18, 10
        draw.rounded_rectangle(
            (bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y),
            radius=8,
            fill=self._style.accent,
        )
        draw.text((left, top), label, font=font, fill=(255, 255, 255))

    def _draw_title(self, draw: ImageDraw.ImageDraw, title: str) -> None:
        font = self._load_font(size=max(42, self._height // 10))
        max_chars = max(12, self._width // 38)
        lines = textwrap.wrap(title, width=max_chars)[:3]
        if len(textwrap.wrap(title, width=max_chars)) > 3:
            lines[-1] = lines[-1].rstrip(".") + "…"

        left = self._width // 16
        top = self._height // 3
        line_gap = max(8, self._height // 60)
        y = top
        for line in lines:
            draw.text((left, y), line, font=font, fill=self._style.title_color)
            bbox = draw.textbbox((left, y), line, font=font)
            y = bbox[3] + line_gap

    def _draw_book_line(self, draw: ImageDraw.ImageDraw, book_title: str) -> None:
        font = self._load_font(size=max(26, self._height // 22))
        label = f"Based on: {book_title}"
        max_chars = max(20, self._width // 28)
        line = textwrap.shorten(label, width=max_chars, placeholder="…")
        left = self._width // 16
        top = int(self._height * 0.78)
        draw.text((left, top), line, font=font, fill=self._style.subtitle_color)
