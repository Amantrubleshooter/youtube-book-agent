"""Thumbnail generation adapters (Pillow)."""

from youtube_book_agent.infrastructure.thumbnail.pillow_generator import (
    PillowThumbnailGenerator,
    ThumbnailError,
    ThumbnailTemplateError,
)

__all__ = ["PillowThumbnailGenerator", "ThumbnailError", "ThumbnailTemplateError"]
