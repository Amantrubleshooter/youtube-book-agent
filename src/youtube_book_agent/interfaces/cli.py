"""Command-line interface for the YouTube Book Agent."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from youtube_book_agent.application.container import build_orchestrator
from youtube_book_agent.domain.enums import JobStatus, Stage
from youtube_book_agent.domain.value_objects import BookInput
from youtube_book_agent.infrastructure.config import Settings, get_settings, reset_settings_cache
from youtube_book_agent.infrastructure.logging_setup import setup_logging


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="youtube-book-agent",
        description="Autonomous YouTube book-summary agent (PDF/title -> upload)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Create and run a new pipeline job")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--pdf", type=Path, help="Path to a book PDF")
    source.add_argument("--title", type=str, help="Book title (LLM summary brief)")
    run.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip YouTube upload (still builds all other artifacts)",
    )

    resume = sub.add_parser("resume", help="Resume a failed/pending job")
    resume.add_argument("--job-id", required=True, help="Job id to resume")
    resume.add_argument("--dry-run", action="store_true", help="Force dry-run upload for this run")

    status = sub.add_parser("status", help="Show job status")
    status.add_argument("--job-id", help="Specific job id (omit to list recent jobs)")
    status.add_argument("--limit", type=int, default=20, help="Max jobs to list")

    serve = sub.add_parser("serve", help="Open the local web UI")
    serve.add_argument("--host", default="127.0.0.1", help="Bind host")
    serve.add_argument("--port", type=int, default=7860, help="Bind port")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    reset_settings_cache()
    settings = get_settings()
    setup_logging(level=settings.log_level, json_logs=settings.log_json)

    dry_override = True if getattr(args, "dry_run", False) else None

    try:
        if args.command == "run":
            return _cmd_run(settings, args, dry_override)
        if args.command == "resume":
            return _cmd_resume(settings, args, dry_override)
        if args.command == "status":
            return _cmd_status(settings, args)
        if args.command == "serve":
            return _cmd_serve(args)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    parser.error(f"Unknown command: {args.command}")
    return 2


def _cmd_run(settings: Settings, args: argparse.Namespace, dry_run: bool | None) -> int:
    if args.pdf is not None:
        pdf = Path(args.pdf)
        if not pdf.is_file():
            print(f"error: PDF not found: {pdf}", file=sys.stderr)
            return 2
        book_input = BookInput.from_pdf(pdf.resolve())
    else:
        book_input = BookInput.from_title(args.title)

    orchestrator = build_orchestrator(settings, dry_run_upload=dry_run)
    job = orchestrator.create_job(book_input)
    print(f"created job {job.id}")
    job = orchestrator.run_job(job.id)
    _print_job_summary(job)
    return 0 if job.status == JobStatus.COMPLETED else 1


def _cmd_resume(settings: Settings, args: argparse.Namespace, dry_run: bool | None) -> int:
    orchestrator = build_orchestrator(settings, dry_run_upload=dry_run)
    job = orchestrator.resume_job(args.job_id)
    _print_job_summary(job)
    return 0 if job.status == JobStatus.COMPLETED else 1


def _cmd_status(settings: Settings, args: argparse.Namespace) -> int:
    orchestrator = build_orchestrator(settings)
    if args.job_id:
        job = orchestrator.get_job(args.job_id)
        if job is None:
            print(f"error: Job not found: {args.job_id}", file=sys.stderr)
            return 2
        _print_job_detail(job)
        return 0

    jobs = orchestrator.list_jobs(limit=args.limit)
    if not jobs:
        print("No jobs found.")
        return 0
    for job in jobs:
        stage = job.current_stage.value if job.current_stage else "-"
        print(f"{job.id}  {job.status.value:10}  stage={stage:20}  {job.book_input.display_name}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        print(
            "error: web UI requires fastapi and uvicorn. Install with:\n"
            "  .\\.venv\\Scripts\\pip.exe install fastapi uvicorn python-multipart",
            file=sys.stderr,
        )
        return 2

    print(f"Open http://{args.host}:{args.port} in your browser")
    uvicorn.run(
        "youtube_book_agent.interfaces.web:app",
        host=args.host,
        port=args.port,
        reload=False,
    )
    return 0


def _print_job_summary(job) -> None:
    print(f"job {job.id}: {job.status.value}")
    if job.artifacts.youtube_video_id:
        print(f"youtube_video_id: {job.artifacts.youtube_video_id}")
    if job.error_message:
        print(f"error: {job.error_message}", file=sys.stderr)
    if job.status != JobStatus.COMPLETED:
        nxt = job.next_runnable_stage()
        if nxt:
            print(f"next_stage: {nxt.value}")
            print(f"resume with: youtube-book-agent resume --job-id {job.id}")


def _print_job_detail(job) -> None:
    print(f"id:        {job.id}")
    print(f"status:    {job.status.value}")
    print(f"input:     {job.book_input.input_type} / {job.book_input.display_name}")
    print(f"workspace: {job.artifacts.workspace_dir}")
    if job.artifacts.youtube_video_id:
        print(f"youtube:   {job.artifacts.youtube_video_id}")
    if job.error_message:
        print(f"error:     {job.error_message}")
    print("stages:")
    for stage in Stage:
        record = job.stages[stage]
        extra = f"  ({record.error_message})" if record.error_message else ""
        print(f"  - {stage.value:22} {record.status.value}{extra}")
