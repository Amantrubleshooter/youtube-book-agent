"""Composition root: wire settings + adapters into the pipeline."""

from __future__ import annotations

from pathlib import Path

from youtube_book_agent.application.pipeline import PipelineDependencies, PipelineOrchestrator
from youtube_book_agent.infrastructure.config import Settings
from youtube_book_agent.infrastructure.llm import LlmBookResolver, LlmScriptGenerator, LlmSeoGenerator, build_llm_client
from youtube_book_agent.infrastructure.pdf import PypdfExtractor
from youtube_book_agent.infrastructure.persistence import SqliteJobStore
from youtube_book_agent.infrastructure.subtitles import ProportionalSubtitleGenerator
from youtube_book_agent.infrastructure.text import BasicTextCleaner, OverlappingTextChunker
from youtube_book_agent.infrastructure.thumbnail import PillowThumbnailGenerator
from youtube_book_agent.infrastructure.tts import PiperTtsEngine
from youtube_book_agent.infrastructure.video import FfmpegVideoRenderer
from youtube_book_agent.infrastructure.youtube import YouTubeDataApiUploader


def build_orchestrator(settings: Settings, *, dry_run_upload: bool | None = None) -> PipelineOrchestrator:
    """Construct a fully wired orchestrator from application settings."""
    settings.ensure_runtime_dirs()
    llm = build_llm_client(settings)
    dry_run = settings.dry_run_upload if dry_run_upload is None else dry_run_upload

    deps = PipelineDependencies(
        job_store=SqliteJobStore(settings.database_path),
        book_resolver=LlmBookResolver(llm),
        pdf_extractor=PypdfExtractor(),
        text_cleaner=BasicTextCleaner(),
        text_chunker=OverlappingTextChunker(),
        script_generator=LlmScriptGenerator(llm),
        tts_engine=PiperTtsEngine(
            piper_bin=settings.piper_bin,
            model_path=settings.piper_model_path,
            length_scale=settings.piper_length_scale,
        ),
        subtitle_generator=ProportionalSubtitleGenerator(max_cue_chars=72, min_cue_seconds=1.2),
        video_renderer=FfmpegVideoRenderer(
            ffmpeg_bin=settings.ffmpeg_path,
            fade_seconds=1.5,
            zoom_end=1.10,
            ambient_volume=0.045,
        ),
        thumbnail_generator=PillowThumbnailGenerator(template=settings.thumbnail_template),
        seo_generator=LlmSeoGenerator(llm),
        youtube_uploader=YouTubeDataApiUploader(
            client_secrets_path=settings.youtube_client_secrets_path,
            token_path=settings.youtube_token_path,
            dry_run=dry_run,
            category_id=settings.youtube_category_id,
            privacy_status=settings.youtube_privacy_status,
        ),
        background_path=settings.default_background_path,
        jobs_dir=settings.jobs_dir,
        piper_bin=Path(settings.piper_bin),
        default_length_scale=settings.piper_length_scale,
        default_piper_model_path=Path(settings.piper_model_path),
        settings=settings,
    )
    return PipelineOrchestrator(deps)
