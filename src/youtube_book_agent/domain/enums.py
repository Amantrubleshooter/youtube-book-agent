"""Domain enumerations for jobs and pipeline stages."""

from __future__ import annotations

from enum import StrEnum


class InputType(StrEnum):
    """How the user supplied the book source."""

    PDF = "pdf"
    TITLE = "title"


class JobStatus(StrEnum):
    """Lifecycle status of a pipeline job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StageStatus(StrEnum):
    """Lifecycle status of a single pipeline stage."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class Stage(StrEnum):
    """Ordered pipeline stages. Resume continues from the first non-completed stage."""

    RESOLVE_SOURCE = "resolve_source"
    EXTRACT_PDF = "extract_pdf"
    CLEAN_TEXT = "clean_text"
    CHUNK_TEXT = "chunk_text"
    GENERATE_SCRIPT = "generate_script"
    SYNTHESIZE_SPEECH = "synthesize_speech"
    GENERATE_SUBTITLES = "generate_subtitles"
    RENDER_VIDEO = "render_video"
    GENERATE_THUMBNAIL = "generate_thumbnail"
    GENERATE_SEO = "generate_seo"
    UPLOAD_YOUTUBE = "upload_youtube"


# Canonical execution order used by the orchestrator (Module 14).
PIPELINE_ORDER: tuple[Stage, ...] = (
    Stage.RESOLVE_SOURCE,
    Stage.EXTRACT_PDF,
    Stage.CLEAN_TEXT,
    Stage.CHUNK_TEXT,
    Stage.GENERATE_SCRIPT,
    Stage.SYNTHESIZE_SPEECH,
    Stage.GENERATE_SUBTITLES,
    Stage.RENDER_VIDEO,
    Stage.GENERATE_THUMBNAIL,
    Stage.GENERATE_SEO,
    Stage.UPLOAD_YOUTUBE,
)


def next_stage(current: Stage | None) -> Stage | None:
    """Return the stage after ``current``, or the first stage when ``current`` is None."""
    if current is None:
        return PIPELINE_ORDER[0]
    try:
        index = PIPELINE_ORDER.index(current)
    except ValueError as exc:
        raise ValueError(f"Unknown stage: {current}") from exc
    if index + 1 >= len(PIPELINE_ORDER):
        return None
    return PIPELINE_ORDER[index + 1]
