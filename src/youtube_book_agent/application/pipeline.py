"""Pipeline orchestrator: run/resume jobs stage-by-stage with durable state."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from youtube_book_agent.application.artifacts import ArtifactStore
from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.enums import InputType, JobStatus, Stage, StageStatus
from youtube_book_agent.domain.ports import (
    BookResolver,
    JobStore,
    PdfExtractor,
    ScriptGenerator,
    SeoGenerator,
    SubtitleGenerator,
    TextChunker,
    TextCleaner,
    ThumbnailGenerator,
    TtsEngine,
    VideoRenderer,
    YouTubeUploader,
)
from youtube_book_agent.domain.value_objects import BookInput, JobOptions, SeoPackage
from youtube_book_agent.infrastructure.config import Settings
from youtube_book_agent.infrastructure.llm import (
    LlmBookResolver,
    LlmScriptGenerator,
    LlmSeoGenerator,
    build_llm_client,
)
from youtube_book_agent.infrastructure.tts.piper_engine import PiperTtsEngine

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PipelineDependencies:
    """Injected adapters required to execute the full pipeline."""

    job_store: JobStore
    book_resolver: BookResolver
    pdf_extractor: PdfExtractor
    text_cleaner: TextCleaner
    text_chunker: TextChunker
    script_generator: ScriptGenerator
    tts_engine: TtsEngine
    subtitle_generator: SubtitleGenerator
    video_renderer: VideoRenderer
    thumbnail_generator: ThumbnailGenerator
    seo_generator: SeoGenerator
    youtube_uploader: YouTubeUploader
    background_path: Path
    jobs_dir: Path
    piper_bin: Path | None = None
    default_length_scale: float = 1.30
    default_piper_model_path: Path | None = None
    settings: Settings | None = None


class PipelineOrchestrator:
    """Create, run, and resume book → YouTube jobs."""

    def __init__(self, deps: PipelineDependencies) -> None:
        self._deps = deps

    def create_job(
        self,
        book_input: BookInput,
        *,
        options: JobOptions | None = None,
    ) -> Job:
        self._deps.jobs_dir.mkdir(parents=True, exist_ok=True)
        # Temporary id folder; finalize after Job.create assigns id.
        staging = self._deps.jobs_dir / "_staging"
        staging.mkdir(parents=True, exist_ok=True)
        job = Job.create(book_input, staging, options=options)
        workspace = self._deps.jobs_dir / job.id
        workspace.mkdir(parents=True, exist_ok=True)
        job.artifacts = job.artifacts.with_updates(workspace_dir=workspace)
        self._deps.job_store.save(job)
        logger.info(
            "Created job %s (%s)",
            job.id,
            book_input.display_name,
            extra={"job_id": job.id, "stage": "-"},
        )
        return job

    def run_job(self, job_id: str) -> Job:
        job = self._require_job(job_id)
        if job.status == JobStatus.COMPLETED:
            logger.info("Job %s already completed", job.id, extra={"job_id": job.id, "stage": "-"})
            return job
        if job.status == JobStatus.CANCELLED:
            raise ValueError(f"Job {job.id} is cancelled and cannot run")

        job.start()
        self._deps.job_store.save(job)

        while (stage := job.next_runnable_stage()) is not None:
            self._execute_stage(job, stage)
            self._deps.job_store.save(job)
            if job.status == JobStatus.FAILED:
                break

        return job

    def resume_job(self, job_id: str) -> Job:
        job = self._require_job(job_id)
        if not job.is_resumable() and job.status != JobStatus.PENDING:
            if job.status == JobStatus.COMPLETED:
                return job
            raise ValueError(f"Job {job.id} is not resumable (status={job.status})")
        return self.run_job(job_id)

    def get_job(self, job_id: str) -> Job | None:
        return self._deps.job_store.get(job_id)

    def list_jobs(self, *, limit: int = 20) -> list[Job]:
        return self._deps.job_store.list_jobs(limit=limit)

    def save_job(self, job: Job) -> None:
        """Persist job state (used by the web UI after attaching uploads)."""
        self._deps.job_store.save(job)

    def _require_job(self, job_id: str) -> Job:
        job = self._deps.job_store.get(job_id)
        if job is None:
            raise KeyError(f"Job not found: {job_id}")
        return job

    def _execute_stage(self, job: Job, stage: Stage) -> None:
        artifacts = ArtifactStore(job.artifacts.workspace_dir)
        logger.info(
            "Starting stage %s",
            stage.value,
            extra={"job_id": job.id, "stage": stage.value},
        )
        job.begin_stage(stage)
        self._deps.job_store.save(job)

        try:
            artifact_path = self._dispatch(job, stage, artifacts)
        except Exception as exc:  # noqa: BLE001 - stage boundary must capture all failures
            message = f"{type(exc).__name__}: {exc}"
            if stage is Stage.GENERATE_SCRIPT:
                progress = artifacts.script_progress()
                if progress and int(progress.get("narrated") or 0) > 0:
                    message = (
                        f"{message} | Script progress saved: "
                        f"{progress['narrated']}/{progress['total']} chapters. "
                        "Continue later with another LLM — remaining chapters resume."
                    )
            logger.exception(
                "Stage %s failed",
                stage.value,
                extra={"job_id": job.id, "stage": stage.value},
            )
            job.fail_stage(stage, message)
            return

        job.complete_stage(stage, artifact_path=str(artifact_path) if artifact_path else None)
        logger.info(
            "Completed stage %s",
            stage.value,
            extra={"job_id": job.id, "stage": stage.value},
        )

    def _dispatch(self, job: Job, stage: Stage, artifacts: ArtifactStore) -> Path | None:
        deps = self._deps

        if stage is Stage.RESOLVE_SOURCE:
            resolver = self._book_resolver_for_job(job)
            document = resolver.resolve(
                job.book_input,
                language=job.options.language,
                target_minutes=job.options.target_minutes,
            )
            path = artifacts.write_source(document)
            job.artifacts = job.artifacts.with_updates(source_text_path=path)
            return path

        if stage is Stage.EXTRACT_PDF:
            if job.book_input.pdf_path is None:
                raise ValueError("PDF path missing for extract_pdf stage")
            document = deps.pdf_extractor.extract(job.book_input.pdf_path)
            path = artifacts.write_source(document)
            job.artifacts = job.artifacts.with_updates(source_text_path=path)
            return path

        if stage is Stage.CLEAN_TEXT:
            source = artifacts.read_source()
            cleaned = deps.text_cleaner.clean(source)
            path = artifacts.write_cleaned(cleaned)
            job.artifacts = job.artifacts.with_updates(cleaned_text_path=path)
            return path

        if stage is Stage.CHUNK_TEXT:
            cleaned = artifacts.read_cleaned()
            chunks = deps.text_chunker.chunk(cleaned.text)
            path = artifacts.write_chunks(chunks)
            job.artifacts = job.artifacts.with_updates(chunks_path=path)
            return path

        if stage is Stage.GENERATE_SCRIPT:
            cleaned = artifacts.read_cleaned()
            chunks = artifacts.read_chunks()
            script_gen = self._script_generator_for_job(job)
            try:
                script = script_gen.generate(
                    book_title=cleaned.title,
                    chunks=chunks,
                    language=job.options.language,
                    target_minutes=job.options.target_minutes,
                    full_text=cleaned.text,
                    checkpoint_path=artifacts.script_partial_path,
                    on_checkpoint=artifacts.write_script_partial,
                )
            except TypeError:
                # Fake / legacy generators may not accept checkpoint kwargs.
                script = script_gen.generate(
                    book_title=cleaned.title,
                    chunks=chunks,
                    language=job.options.language,
                    target_minutes=job.options.target_minutes,
                    full_text=cleaned.text,
                )
            path = artifacts.write_script(script)
            artifacts.clear_script_partial()
            job.artifacts = job.artifacts.with_updates(script_path=path)
            return path

        if stage is Stage.SYNTHESIZE_SPEECH:
            script = artifacts.read_script()
            tts = self._tts_for_job(job)
            path = tts.synthesize(script.sections.as_narration(), artifacts.audio_path)
            job.artifacts = job.artifacts.with_updates(audio_path=path)
            return path

        if stage is Stage.GENERATE_SUBTITLES:
            script = artifacts.read_script()
            if job.artifacts.audio_path is None:
                raise FileNotFoundError("Audio artifact missing before subtitles")
            path = deps.subtitle_generator.generate(
                script_text=script.sections.as_narration(),
                audio_path=job.artifacts.audio_path,
                output_path=artifacts.subtitles_path,
            )
            job.artifacts = job.artifacts.with_updates(subtitles_path=path)
            return path

        if stage is Stage.RENDER_VIDEO:
            audio = job.artifacts.audio_path
            subs = job.artifacts.subtitles_path
            if audio is None or subs is None:
                raise FileNotFoundError("Audio/subtitles required before render_video")
            background = self._background_for_job(job)
            if not background.is_file():
                raise FileNotFoundError(
                    f"Background image not found: {background}. "
                    "Upload a background or set DEFAULT_BACKGROUND_PATH in .env"
                )
            path = deps.video_renderer.render(
                audio_path=audio,
                subtitles_path=subs,
                background_path=background,
                output_path=artifacts.video_path,
            )
            job.artifacts = job.artifacts.with_updates(video_path=path)
            return path

        if stage is Stage.GENERATE_THUMBNAIL:
            script = artifacts.read_script()
            # Prefer SEO title later; at this stage use a strong working title from script hook.
            working_title = script.sections.hook.strip().split(".")[0][:90] or script.book_title
            path = deps.thumbnail_generator.generate(
                title=working_title,
                book_title=script.book_title,
                output_path=artifacts.thumbnail_path,
            )
            job.artifacts = job.artifacts.with_updates(thumbnail_path=path)
            return path

        if stage is Stage.GENERATE_SEO:
            script = artifacts.read_script()
            seo_gen = self._seo_generator_for_job(job)
            seo = seo_gen.generate(
                book_title=script.book_title,
                script=script,
                language=job.options.language,
            )
            path = artifacts.write_seo(seo)
            job.artifacts = job.artifacts.with_updates(seo_path=path)
            if job.options.upload_mode == "parts":
                self._ensure_part_videos(job, artifacts)
            return path

        if stage is Stage.UPLOAD_YOUTUBE:
            return self._upload_stage(job, artifacts)

        raise ValueError(f"Unsupported stage: {stage}")

    def upload_job(self, job_id: str, *, upload_mode: str | None = None) -> Job:
        """Upload a finished local video (full or parts) without rebuilding."""
        job = self._require_job(job_id)
        if not job.can_upload_now() and job.stages[Stage.UPLOAD_YOUTUBE].status != StageStatus.SKIPPED:
            if job.artifacts.youtube_video_id or job.artifacts.youtube_part_ids:
                return job
        job.prepare_deferred_upload(upload_mode=upload_mode)
        self._deps.job_store.save(job)
        return self.run_job(job_id)

    def _ensure_part_videos(self, job: Job, artifacts: ArtifactStore) -> None:
        from youtube_book_agent.infrastructure.video.part_splitter import (
            build_parts,
            write_parts_manifest,
        )

        settings = self._deps.settings
        ffmpeg = settings.ffmpeg_path if settings is not None else "ffmpeg"
        script = artifacts.read_script()
        if not script.sections.chapters:
            return
        seo = (
            artifacts.read_seo()
            if artifacts.seo_path.is_file()
            else SeoPackage(
                title=script.book_title[:100],
                description=f"Audiobook-style walkthrough of {script.book_title}.",
                tags=(script.book_title,),
                hashtags=("Audiobook",),
            )
        )
        if job.artifacts.video_path is None:
            return
        parts = build_parts(
            ffmpeg_bin=ffmpeg,
            script=script,
            source_video=job.artifacts.video_path,
            output_dir=artifacts.parts_dir,
            base_seo=seo,
        )
        if not parts:
            return
        manifest = write_parts_manifest(artifacts.parts_manifest_path, parts)
        job.artifacts = job.artifacts.with_updates(parts_manifest_path=manifest)

    def _upload_stage(self, job: Job, artifacts: ArtifactStore) -> Path | None:
        from youtube_book_agent.infrastructure.video.part_splitter import read_parts_manifest

        video = job.artifacts.video_path
        thumb = job.artifacts.thumbnail_path
        if video is None or thumb is None:
            raise FileNotFoundError("Video/thumbnail required before upload")
        seo = artifacts.read_seo()

        mode = job.options.upload_mode
        if mode == "parts":
            if job.artifacts.parts_manifest_path is None or not Path(
                job.artifacts.parts_manifest_path
            ).is_file():
                self._ensure_part_videos(job, artifacts)
            if job.artifacts.parts_manifest_path is None:
                mode = "full"
            else:
                rows = read_parts_manifest(Path(job.artifacts.parts_manifest_path))
                part_ids: list[str] = []
                for row in rows:
                    part_path = Path(str(row["path"]))
                    part_seo = SeoPackage(
                        title=str(row["title"])[:100],
                        description=str(row.get("description") or seo.description),
                        tags=seo.tags,
                        hashtags=seo.hashtags,
                    )
                    part_ids.append(
                        self._deps.youtube_uploader.upload(
                            video_path=part_path,
                            thumbnail_path=thumb,
                            seo=part_seo,
                        )
                    )
                job.artifacts = job.artifacts.with_updates(
                    youtube_part_ids=tuple(part_ids),
                    youtube_video_id=part_ids[0] if part_ids else None,
                )
                return video

        video_id = self._deps.youtube_uploader.upload(
            video_path=video,
            thumbnail_path=thumb,
            seo=seo,
        )
        job.artifacts = job.artifacts.with_updates(youtube_video_id=video_id)
        return video

    def _background_for_job(self, job: Job) -> Path:
        if job.options.background_path is not None:
            return Path(job.options.background_path)
        return self._deps.background_path

    def _llm_for_job(self, job: Job):
        if self._deps.settings is None:
            return None
        return build_llm_client(
            self._deps.settings,
            provider=job.options.llm_provider,
            model=job.options.llm_model,
            gemini_model=job.options.gemini_model,
        )

    def _book_resolver_for_job(self, job: Job) -> BookResolver:
        llm = self._llm_for_job(job)
        if llm is None:
            return self._deps.book_resolver
        return LlmBookResolver(llm)

    def _script_generator_for_job(self, job: Job) -> ScriptGenerator:
        llm = self._llm_for_job(job)
        if llm is None:
            return self._deps.script_generator
        return LlmScriptGenerator(llm)

    def _seo_generator_for_job(self, job: Job) -> SeoGenerator:
        llm = self._llm_for_job(job)
        if llm is None:
            return self._deps.seo_generator
        return LlmSeoGenerator(llm)

    def _tts_for_job(self, job: Job) -> TtsEngine:
        opts = job.options
        model = opts.piper_model_path
        scale = opts.length_scale
        if model is None and scale is None:
            return self._deps.tts_engine

        piper_bin = self._deps.piper_bin
        default_model = self._deps.default_piper_model_path
        if piper_bin is None or default_model is None:
            return self._deps.tts_engine

        return PiperTtsEngine(
            piper_bin=piper_bin,
            model_path=model or default_model,
            length_scale=scale if scale is not None else self._deps.default_length_scale,
        )
