"""Immutable domain value objects."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path


@dataclass(frozen=True, slots=True)
class BookInput:
    """User-supplied job input: either a PDF path or a book title."""

    input_type: str  # InputType value; kept as str to avoid circular import at call sites
    pdf_path: Path | None = None
    title: str | None = None

    def __post_init__(self) -> None:
        if self.input_type == "pdf":
            if self.pdf_path is None:
                raise ValueError("pdf_path is required when input_type is 'pdf'")
            if self.title is not None:
                raise ValueError("title must be None when input_type is 'pdf'")
        elif self.input_type == "title":
            if not self.title or not self.title.strip():
                raise ValueError("title is required when input_type is 'title'")
            if self.pdf_path is not None:
                raise ValueError("pdf_path must be None when input_type is 'title'")
        else:
            raise ValueError(f"Unsupported input_type: {self.input_type}")

    @classmethod
    def from_pdf(cls, path: Path) -> BookInput:
        return cls(input_type="pdf", pdf_path=path)

    @classmethod
    def from_title(cls, title: str) -> BookInput:
        return cls(input_type="title", title=title.strip())

    @property
    def display_name(self) -> str:
        if self.input_type == "pdf" and self.pdf_path is not None:
            return self.pdf_path.stem
        return self.title or "unknown"


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """Resolved source text before cleaning/chunking."""

    title: str
    text: str
    origin: str  # e.g. "pdf", "llm_summary"
    page_count: int | None = None


@dataclass(frozen=True, slots=True)
class TextChunk:
    """One context-preserving chunk of cleaned book text."""

    index: int
    text: str
    token_estimate: int
    start_char: int
    end_char: int


@dataclass(frozen=True, slots=True)
class ChapterNarration:
    """One chapter of audiobook-style spoken narration."""

    number: int
    title: str
    narration: str

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ValueError("chapter number must be >= 1")
        if not self.title.strip():
            raise ValueError("chapter title must not be empty")
        if not self.narration.strip():
            raise ValueError("chapter narration must not be empty")


@dataclass(frozen=True, slots=True)
class ScriptSections:
    """YouTube audiobook-style script: intro + chapter walkthrough + close."""

    hook: str
    introduction: str
    main_lessons: str = ""
    practical_examples: str = ""
    conclusion: str = ""
    call_to_action: str = ""
    chapters: tuple[ChapterNarration, ...] = ()

    def as_narration(self) -> str:
        """Concatenate sections in speaking order for TTS (chapter by chapter)."""
        parts: list[str] = [self.hook, self.introduction]
        if self.chapters:
            for index, chapter in enumerate(self.chapters):
                # Soft spoken bridge — narration itself should also connect chapters.
                if index == 0:
                    heading = f"Chapter {chapter.number}. {chapter.title}."
                else:
                    heading = (
                        f"And now, chapter {chapter.number}. {chapter.title}."
                    )
                parts.append(f"{heading}\n\n{chapter.narration.strip()}")
        else:
            # Legacy short-summary scripts without structured chapters.
            parts.append(self.main_lessons)
            parts.append(self.practical_examples)
        parts.append(self.conclusion)
        parts.append(self.call_to_action)
        return "\n\n".join(part.strip() for part in parts if part and part.strip())


@dataclass(frozen=True, slots=True)
class ScriptDocument:
    """Full generated script with metadata."""

    book_title: str
    sections: ScriptSections
    word_count: int


@dataclass(frozen=True, slots=True)
class SeoPackage:
    """YouTube SEO metadata generated for upload."""

    title: str
    description: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    hashtags: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("SEO title must not be empty")
        if len(self.title) > 100:
            raise ValueError("YouTube titles must be <= 100 characters")


@dataclass(frozen=True, slots=True)
class JobOptions:
    """Per-job overrides for voice, speech, language, length, and LLM."""

    voice: str = "en_female_lessac"
    length_scale: float | None = None
    background_path: Path | None = None
    piper_model_path: Path | None = None
    language: str = "english"  # english | hindi
    target_minutes: int = 6
    llm_provider: str = "auto"  # auto | gemini | groq | openrouter | xai | ollama
    llm_model: str | None = None
    gemini_model: str | None = None  # legacy alias
    # local = save video on disk, skip YouTube until user uploads from UI
    # full  = upload one complete video when ready
    # parts = also cut chapter-group videos and upload those as a series
    upload_mode: str = "full"

    def __post_init__(self) -> None:
        # Legacy aliases from the first web UI.
        voice = self.voice
        if voice == "female":
            object.__setattr__(self, "voice", "en_female_lessac")
        elif voice == "male":
            object.__setattr__(self, "voice", "en_male_ryan")

        provider = (self.llm_provider or "auto").strip().lower() or "auto"
        object.__setattr__(self, "llm_provider", provider)

        upload_mode = (self.upload_mode or "local").strip().lower() or "local"
        object.__setattr__(self, "upload_mode", upload_mode)

        # Migrate old jobs that only stored gemini_model.
        if self.llm_model is None and self.gemini_model:
            object.__setattr__(self, "llm_model", self.gemini_model)
            if provider == "auto":
                object.__setattr__(self, "llm_provider", "gemini")

        if self.language not in {"english", "hindi"}:
            raise ValueError(f"Unsupported language: {self.language}")
        if self.length_scale is not None and self.length_scale <= 0:
            raise ValueError("length_scale must be > 0")
        if self.target_minutes < 1 or self.target_minutes > 30:
            raise ValueError("target_minutes must be between 1 and 30")
        if provider not in {"auto", "gemini", "groq", "openrouter", "xai", "ollama"}:
            raise ValueError(f"Unsupported llm_provider: {provider}")
        if upload_mode not in {"local", "full", "parts"}:
            raise ValueError("upload_mode must be local, full, or parts")

    def with_updates(self, **kwargs: object) -> JobOptions:
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, str | float | int | None]:
        return {
            "voice": self.voice,
            "length_scale": self.length_scale,
            "background_path": str(self.background_path) if self.background_path else None,
            "piper_model_path": str(self.piper_model_path) if self.piper_model_path else None,
            "language": self.language,
            "target_minutes": self.target_minutes,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "gemini_model": self.gemini_model
            or (self.llm_model if self.llm_provider == "gemini" else None),
            "upload_mode": self.upload_mode,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object] | None) -> JobOptions:
        if not data:
            return cls()
        bg = data.get("background_path")
        model = data.get("piper_model_path")
        scale = data.get("length_scale")
        minutes = data.get("target_minutes")
        gemini = data.get("gemini_model")
        llm_model = data.get("llm_model")
        provider = data.get("llm_provider")
        upload_mode = data.get("upload_mode")
        # Legacy dry_run jobs → treat as local save.
        if not upload_mode and data.get("dry_run"):
            upload_mode = "local"
        return cls(
            voice=str(data.get("voice") or "en_female_lessac"),
            length_scale=float(scale) if scale is not None else None,
            background_path=Path(str(bg)) if bg else None,
            piper_model_path=Path(str(model)) if model else None,
            language=str(data.get("language") or "english"),
            target_minutes=int(minutes) if minutes is not None else 6,
            llm_provider=str(provider or "auto"),
            llm_model=str(llm_model) if llm_model else None,
            gemini_model=str(gemini) if gemini else None,
            upload_mode=str(upload_mode or "full"),
        )


@dataclass(frozen=True, slots=True)
class JobArtifacts:
    """Filesystem artifact paths produced by pipeline stages (all optional until created)."""

    workspace_dir: Path
    source_text_path: Path | None = None
    cleaned_text_path: Path | None = None
    chunks_path: Path | None = None
    script_path: Path | None = None
    audio_path: Path | None = None
    subtitles_path: Path | None = None
    video_path: Path | None = None
    thumbnail_path: Path | None = None
    seo_path: Path | None = None
    youtube_video_id: str | None = None
    parts_manifest_path: Path | None = None
    youtube_part_ids: tuple[str, ...] = ()

    def with_updates(self, **kwargs: object) -> JobArtifacts:
        """Return a copy with selected fields replaced."""
        data: dict[str, object] = {
            "workspace_dir": self.workspace_dir,
            "source_text_path": self.source_text_path,
            "cleaned_text_path": self.cleaned_text_path,
            "chunks_path": self.chunks_path,
            "script_path": self.script_path,
            "audio_path": self.audio_path,
            "subtitles_path": self.subtitles_path,
            "video_path": self.video_path,
            "thumbnail_path": self.thumbnail_path,
            "seo_path": self.seo_path,
            "youtube_video_id": self.youtube_video_id,
            "parts_manifest_path": self.parts_manifest_path,
            "youtube_part_ids": self.youtube_part_ids,
        }
        data.update(kwargs)
        return JobArtifacts(**data)  # type: ignore[arg-type]
