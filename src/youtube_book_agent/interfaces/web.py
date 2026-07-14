"""FastAPI web UI for creating and resuming book → YouTube jobs."""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from youtube_book_agent.application.container import build_orchestrator
from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.enums import PIPELINE_ORDER, JobStatus
from youtube_book_agent.domain.value_objects import BookInput, JobOptions
from youtube_book_agent.infrastructure.config import get_settings, reset_settings_cache
from youtube_book_agent.infrastructure.logging_setup import setup_logging
from youtube_book_agent.infrastructure.tts.voices import (
    length_scale_from_speed,
    list_voices,
    normalize_voice_id,
    resolve_voice_model,
    word_targets_for_minutes,
)
from youtube_book_agent.infrastructure.llm.providers import list_llm_providers

logger = logging.getLogger(__name__)

_STATIC_DIR = Path(__file__).with_name("web_static")
_run_lock = threading.Lock()
_running_jobs: set[str] = set()


def create_app() -> FastAPI:
    reset_settings_cache()
    settings = get_settings()
    setup_logging(level=settings.log_level, json_logs=settings.log_json)

    app = FastAPI(title="YouTube Book Agent", version="0.1.0")
    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")

    @app.get("/", response_class=HTMLResponse)
    def home() -> FileResponse:
        return FileResponse(_STATIC_DIR / "index.html")

    @app.get("/api/options")
    def api_options() -> dict:
        settings = get_settings()
        providers = list_llm_providers(settings)
        return {
            "voices": [
                {
                    "id": v.id,
                    "label": v.label,
                    "gender": v.gender,
                    "language": v.language,
                    "available": v.available,
                }
                for v in list_voices(settings)
            ],
            "speeds": [
                {"id": "slow", "label": "Slow (audiobook calm)"},
                {"id": "normal", "label": "Normal (YouTube audiobook)"},
                {"id": "fast", "label": "Fast"},
            ],
            "languages": [
                {"id": "english", "label": "English (Indian audience)"},
                {"id": "hindi", "label": "Hindi"},
            ],
            "llm_providers": [
                {
                    "id": p.id,
                    "label": p.label,
                    "configured": p.configured,
                    "default_model": p.default_model,
                    "hint": p.hint,
                    "models": [{"id": m.id, "label": m.label} for m in p.models],
                }
                for p in providers
            ],
            "default_llm_provider": settings.default_llm_provider or "auto",
            # Back-compat for older UI JS
            "gemini_models": [
                {"id": m.id, "label": m.label}
                for p in providers
                if p.id == "gemini"
                for m in p.models
            ],
            "default_gemini_model": settings.gemini_model,
            "target_minutes": {"min": 3, "max": 15, "default": 6, "buffer": 2},
            "upload_modes": [
                {
                    "id": "local",
                    "label": "Save locally (upload later from UI)",
                },
                {
                    "id": "full",
                    "label": "Upload full video when done",
                },
                {
                    "id": "parts",
                    "label": "Cut into parts + upload as series",
                },
            ],
            "default_upload_mode": "local",
        }

    @app.get("/api/voices")
    def api_voices() -> dict:
        # Back-compat alias.
        return api_options()

    @app.get("/api/jobs")
    def api_list_jobs(limit: int = 20) -> dict:
        orch = build_orchestrator(get_settings())
        jobs = orch.list_jobs(limit=limit)
        return {"jobs": [_job_payload(j) for j in jobs]}

    @app.get("/api/jobs/{job_id}")
    def api_get_job(job_id: str) -> dict:
        orch = build_orchestrator(get_settings())
        job = orch.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        return _job_payload(job)

    @app.post("/api/jobs")
    async def api_create_job(
        background_tasks: BackgroundTasks,
        source_type: Annotated[str, Form()] = "title",
        title: Annotated[str | None, Form()] = None,
        voice: Annotated[str, Form()] = "en_female_lessac",
        speed: Annotated[str, Form()] = "normal",
        language: Annotated[str, Form()] = "english",
        target_minutes: Annotated[int, Form()] = 6,
        llm_provider: Annotated[str, Form()] = "auto",
        llm_model: Annotated[str | None, Form()] = None,
        gemini_model: Annotated[str | None, Form()] = None,
        upload_mode: Annotated[str, Form()] = "local",
        dry_run: Annotated[str, Form()] = "false",
        pdf: UploadFile | None = File(None),
        background: UploadFile | None = File(None),
    ) -> dict:
        settings = get_settings()
        # dry_run checkbox still forces local-only behavior.
        force_local = dry_run.lower() in {"1", "true", "yes"}
        mode = "local" if force_local else (upload_mode or "local").strip().lower()
        if mode not in {"local", "full", "parts"}:
            raise HTTPException(status_code=400, detail="upload_mode must be local, full, or parts")
        orch = build_orchestrator(
            settings,
            dry_run_upload=True if mode == "local" else None,
        )

        if source_type not in {"title", "pdf"}:
            raise HTTPException(status_code=400, detail="source_type must be title or pdf")
        if language not in {"english", "hindi"}:
            raise HTTPException(status_code=400, detail="language must be english or hindi")
        if target_minutes < 1 or target_minutes > 30:
            raise HTTPException(status_code=400, detail="target_minutes must be 1–30")

        provider = (llm_provider or settings.default_llm_provider or "auto").strip().lower()
        # Legacy form field
        if (not llm_model) and gemini_model:
            provider = "gemini"
            llm_model = gemini_model

        voice_id = normalize_voice_id(voice)
        try:
            length_scale = length_scale_from_speed(speed)
            model_path = resolve_voice_model(settings, voice_id)
            options = JobOptions(
                voice=voice_id,
                length_scale=length_scale,
                piper_model_path=model_path,
                language=language,
                target_minutes=target_minutes,
                llm_provider=provider,
                llm_model=(llm_model or None),
                gemini_model=gemini_model if provider == "gemini" else None,
                upload_mode=mode,
            )
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Warn if voice language mismatches summary language (still allow).
        voice_meta = next((v for v in list_voices(settings) if v.id == voice_id), None)
        if voice_meta and voice_meta.language != language:
            logger.warning(
                "Voice %s is for %s but summary language is %s",
                voice_id,
                voice_meta.language,
                language,
            )

        if source_type == "title":
            if not title or not title.strip():
                raise HTTPException(status_code=400, detail="Book title is required")
            book_input = BookInput.from_title(title)
        else:
            if pdf is None or not pdf.filename:
                raise HTTPException(status_code=400, detail="PDF file is required")
            book_input = BookInput.from_pdf(Path("_pending.pdf"))

        job = orch.create_job(book_input, options=options)
        workspace = job.artifacts.workspace_dir

        if source_type == "pdf":
            assert pdf is not None
            dest = workspace / "source.pdf"
            with dest.open("wb") as out:
                shutil.copyfileobj(pdf.file, out)
            job.book_input = BookInput.from_pdf(dest.resolve())
            orch.save_job(job)

        if background is not None and background.filename:
            suffix = Path(background.filename).suffix.lower() or ".jpg"
            if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
                raise HTTPException(
                    status_code=400,
                    detail="Background must be jpg, png, or webp",
                )
            bg_path = workspace / f"background{suffix}"
            with bg_path.open("wb") as out:
                shutil.copyfileobj(background.file, out)
            job.options = job.options.with_updates(background_path=bg_path.resolve())
            orch.save_job(job)

        background_tasks.add_task(_run_job_safe, job.id, "true" if mode == "local" else "false")
        return {"ok": True, "job": _job_payload(job), "message": "Job started"}

    @app.post("/api/jobs/{job_id}/resume")
    def api_resume_job(
        job_id: str,
        background_tasks: BackgroundTasks,
        dry_run: Annotated[str, Form()] = "false",
        llm_provider: Annotated[str | None, Form()] = None,
        llm_model: Annotated[str | None, Form()] = None,
        gemini_model: Annotated[str | None, Form()] = None,
        upload_mode: Annotated[str | None, Form()] = None,
    ) -> dict:
        orch = build_orchestrator(get_settings())
        job = orch.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        if job.status == JobStatus.COMPLETED:
            return {"ok": True, "job": _job_payload(job), "message": "Already completed"}
        if job.status == JobStatus.RUNNING or job_id in _running_jobs:
            raise HTTPException(status_code=409, detail="Job is already running")
        if not job.is_resumable() and job.status != JobStatus.PENDING:
            raise HTTPException(
                status_code=400,
                detail=f"Job is not resumable (status={job.status.value})",
            )

        updates: dict[str, object] = {}
        if llm_provider and llm_provider.strip():
            updates["llm_provider"] = llm_provider.strip().lower()
        if llm_model and llm_model.strip():
            updates["llm_model"] = llm_model.strip()
        elif gemini_model and gemini_model.strip():
            updates["llm_provider"] = "gemini"
            updates["llm_model"] = gemini_model.strip()
            updates["gemini_model"] = gemini_model.strip()
        if upload_mode and upload_mode.strip():
            updates["upload_mode"] = upload_mode.strip().lower()
        if updates:
            try:
                job.options = job.options.with_updates(**updates)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            orch.save_job(job)

        background_tasks.add_task(_run_job_safe, job_id, dry_run, resume=True)
        return {"ok": True, "job": _job_payload(job), "message": "Resume started"}

    @app.post("/api/jobs/{job_id}/upload")
    def api_upload_job(
        job_id: str,
        background_tasks: BackgroundTasks,
        upload_mode: Annotated[str, Form()] = "full",
    ) -> dict:
        orch = build_orchestrator(get_settings(), dry_run_upload=False)
        job = orch.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        if job_id in _running_jobs or job.status == JobStatus.RUNNING:
            raise HTTPException(status_code=409, detail="Job is already running")
        mode = (upload_mode or "full").strip().lower()
        if mode not in {"full", "parts"}:
            raise HTTPException(status_code=400, detail="upload_mode for upload must be full or parts")
        if not job.can_upload_now():
            # Allow forcing prepare when video exists but flags disagree.
            if job.artifacts.video_path is None:
                raise HTTPException(status_code=400, detail="No finished video to upload yet")
        background_tasks.add_task(_upload_job_safe, job_id, mode)
        return {"ok": True, "job": _job_payload(job), "message": "Upload started"}

    return app


def _run_job_safe(job_id: str, dry_run: str, *, resume: bool = False) -> None:
    with _run_lock:
        if job_id in _running_jobs:
            return
        _running_jobs.add(job_id)
    try:
        settings = get_settings()
        dry = True if str(dry_run).lower() in {"1", "true", "yes"} else None
        orch = build_orchestrator(settings, dry_run_upload=dry)
        if resume:
            orch.resume_job(job_id)
        else:
            orch.run_job(job_id)
    except Exception:  # noqa: BLE001
        logger.exception("Background job %s failed", job_id)
    finally:
        with _run_lock:
            _running_jobs.discard(job_id)


def _upload_job_safe(job_id: str, upload_mode: str) -> None:
    with _run_lock:
        if job_id in _running_jobs:
            return
        _running_jobs.add(job_id)
    try:
        orch = build_orchestrator(get_settings(), dry_run_upload=False)
        orch.upload_job(job_id, upload_mode=upload_mode)
    except Exception:  # noqa: BLE001
        logger.exception("Background upload for job %s failed", job_id)
    finally:
        with _run_lock:
            _running_jobs.discard(job_id)


def _friendly_error(message: str | None) -> str | None:
    if not message:
        return None
    lower = message.lower()
    if "script progress saved" in lower:
        return (
            "Free LLM quota hit mid-script — progress is saved. "
            "Switch provider/model (or try again tomorrow) and Continue remaining chapters."
        )
    if "429" in message or "quota" in lower:
        return (
            "LLM quota / rate limit hit. Switch provider (e.g. Groq) or model below, "
            "then click Continue."
        )
    if "503" in message or "temporarily unavailable" in lower:
        return (
            "LLM is temporarily unavailable. Wait a minute, or switch provider/model, "
            "then click Continue."
        )
    if "api key is not configured" in lower or "authentication failed" in lower:
        return (
            "API key missing or invalid for that provider. Add it in .env "
            "(GROQ_API_KEY / OPENROUTER_API_KEY / XAI_API_KEY / GEMINI_API_KEY), "
            "restart serve, then Continue."
        )
    if "ollama unreachable" in lower and "both failed" in lower:
        return (
            "Ollama is off and cloud LLM also failed. Switch provider below and Continue."
        )
    if "all llm providers failed" in lower:
        return (
            "All configured LLMs failed. Add a Groq/OpenRouter key in .env, "
            "or switch provider, then Continue."
        )
    if "ollama unreachable" in lower:
        return "Ollama is not running (cloud fallback will be used if available)."
    return message


def _job_payload(job: Job) -> dict:
    from youtube_book_agent.application.artifacts import ArtifactStore

    stages = []
    for stage in PIPELINE_ORDER:
        record = job.stages.get(stage)
        if record is None:
            continue
        stages.append(
            {
                "stage": stage.value,
                "status": record.status.value,
                "error": _friendly_error(record.error_message),
            }
        )
    min_w, max_w = word_targets_for_minutes(
        job.options.target_minutes,
        language=job.options.language,
    )
    progress = None
    workspace = job.artifacts.workspace_dir
    if workspace is not None:
        progress = ArtifactStore(workspace).script_progress()
    video_path = job.artifacts.video_path
    return {
        "id": job.id,
        "status": job.status.value,
        "display_name": job.book_input.display_name,
        "input_type": job.book_input.input_type,
        "current_stage": job.current_stage.value if job.current_stage else None,
        "error": _friendly_error(job.error_message),
        "raw_error": job.error_message,
        "youtube_video_id": job.artifacts.youtube_video_id,
        "youtube_part_ids": list(job.artifacts.youtube_part_ids),
        "voice": job.options.voice,
        "language": job.options.language,
        "target_minutes": job.options.target_minutes,
        "target_word_range": [min_w, max_w],
        "llm_provider": job.options.llm_provider,
        "llm_model": job.options.llm_model,
        "gemini_model": job.options.gemini_model or job.options.llm_model,
        "length_scale": job.options.length_scale,
        "upload_mode": job.options.upload_mode,
        "script_progress": progress,
        "has_local_video": bool(video_path and Path(video_path).is_file()),
        "local_video_path": str(video_path) if video_path else None,
        "can_upload": job.can_upload_now(),
        "resumable": job.is_resumable() or job.status == JobStatus.PENDING,
        "running": job.id in _running_jobs or job.status == JobStatus.RUNNING,
        "stages": stages,
        "updated_at": job.updated_at.isoformat(),
    }


app = create_app()
