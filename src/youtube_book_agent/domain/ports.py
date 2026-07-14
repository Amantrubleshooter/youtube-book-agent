"""Ports (interfaces) that infrastructure adapters must implement.

The application layer depends only on these Protocols — never on concrete I/O.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.value_objects import (
    BookInput,
    ScriptDocument,
    SeoPackage,
    SourceDocument,
    TextChunk,
)


@runtime_checkable
class JobStore(Protocol):
    """Persistence for jobs and stage progress (resume support)."""

    def save(self, job: Job) -> None:
        """Insert or update a job and its stage records."""

    def get(self, job_id: str) -> Job | None:
        """Load a job by id, or None if missing."""

    def list_jobs(self, *, limit: int = 50) -> list[Job]:
        """Return recent jobs, newest first."""


@runtime_checkable
class PdfExtractor(Protocol):
    """Extract raw text from a PDF file."""

    def extract(self, pdf_path: Path) -> SourceDocument:
        """Return title + raw text extracted from ``pdf_path``."""


@runtime_checkable
class TextCleaner(Protocol):
    """Normalize extracted or generated source text."""

    def clean(self, document: SourceDocument) -> SourceDocument:
        """Return a cleaned copy of ``document``."""


@runtime_checkable
class TextChunker(Protocol):
    """Split cleaned text into context-preserving chunks."""

    def chunk(self, text: str) -> list[TextChunk]:
        """Return ordered chunks covering ``text``."""


@runtime_checkable
class BookResolver(Protocol):
    """Resolve a book title into a source document (LLM summary brief for v1)."""

    def resolve(self, book_input: BookInput) -> SourceDocument:
        """Produce source text for the given input."""


@runtime_checkable
class ScriptGenerator(Protocol):
    """Generate an engaging YouTube script from book chunks."""

    def generate(self, *, book_title: str, chunks: list[TextChunk]) -> ScriptDocument:
        """Return a structured script (hook → CTA)."""


@runtime_checkable
class TtsEngine(Protocol):
    """Offline text-to-speech (Piper)."""

    def synthesize(self, text: str, output_path: Path) -> Path:
        """Write narration audio to ``output_path`` and return that path."""


@runtime_checkable
class SubtitleGenerator(Protocol):
    """Build subtitle files from narration audio + script text."""

    def generate(self, *, script_text: str, audio_path: Path, output_path: Path) -> Path:
        """Write SRT/VTT to ``output_path`` and return that path."""


@runtime_checkable
class VideoRenderer(Protocol):
    """Compose final video with FFmpeg (Ken Burns / fades / subtitles)."""

    def render(
        self,
        *,
        audio_path: Path,
        subtitles_path: Path,
        background_path: Path,
        output_path: Path,
    ) -> Path:
        """Write the video file and return ``output_path``."""


@runtime_checkable
class ThumbnailGenerator(Protocol):
    """Create a YouTube thumbnail from a template."""

    def generate(self, *, title: str, book_title: str, output_path: Path) -> Path:
        """Write a thumbnail image and return ``output_path``."""


@runtime_checkable
class SeoGenerator(Protocol):
    """Produce SEO title, description, tags, and hashtags."""

    def generate(self, *, book_title: str, script: ScriptDocument) -> SeoPackage:
        """Return upload-ready SEO metadata."""


@runtime_checkable
class YouTubeUploader(Protocol):
    """Upload video + thumbnail + metadata via the YouTube Data API."""

    def upload(
        self,
        *,
        video_path: Path,
        thumbnail_path: Path,
        seo: SeoPackage,
    ) -> str:
        """Upload and return the YouTube video id."""
