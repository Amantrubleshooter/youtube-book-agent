"""Unit tests for Job entity lifecycle and resume semantics."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.enums import JobStatus, Stage, StageStatus
from youtube_book_agent.domain.value_objects import BookInput, JobOptions


def test_title_job_skips_pdf_extraction(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("Deep Work"), tmp_path / "job1")
    assert job.stages[Stage.EXTRACT_PDF].status == StageStatus.SKIPPED
    assert job.next_runnable_stage() == Stage.RESOLVE_SOURCE


def test_pdf_job_skips_resolve_keeps_extract(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_pdf(Path("book.pdf")), tmp_path / "job2")
    assert job.stages[Stage.RESOLVE_SOURCE].status == StageStatus.SKIPPED
    assert job.stages[Stage.EXTRACT_PDF].status == StageStatus.PENDING
    assert job.next_runnable_stage() == Stage.EXTRACT_PDF


def test_job_runs_stages_until_complete(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("Atomic Habits"), tmp_path / "job3")
    job.start()
    assert job.status == JobStatus.RUNNING

    while (stage := job.next_runnable_stage()) is not None:
        job.begin_stage(stage)
        job.complete_stage(stage, artifact_path=f"{stage}.out")

    assert job.status == JobStatus.COMPLETED
    assert job.next_runnable_stage() is None
    assert job.stages[Stage.EXTRACT_PDF].status == StageStatus.SKIPPED
    assert job.stages[Stage.UPLOAD_YOUTUBE].status == StageStatus.COMPLETED


def test_local_upload_mode_skips_youtube(tmp_path: Path) -> None:
    job = Job.create(
        BookInput.from_title("Local Book"),
        tmp_path / "job_local",
        options=JobOptions(upload_mode="local"),
    )
    assert job.stages[Stage.UPLOAD_YOUTUBE].status == StageStatus.SKIPPED
    job.start()
    while (stage := job.next_runnable_stage()) is not None:
        job.begin_stage(stage)
        job.complete_stage(stage)
    assert job.status == JobStatus.COMPLETED
    video = tmp_path / "video.mp4"
    thumb = tmp_path / "thumb.png"
    seo = tmp_path / "seo.json"
    video.write_bytes(b"x")
    thumb.write_bytes(b"x")
    seo.write_text("{}", encoding="utf-8")
    job.artifacts = job.artifacts.with_updates(
        video_path=video,
        thumbnail_path=thumb,
        seo_path=seo,
    )
    assert job.can_upload_now()
    job.prepare_deferred_upload(upload_mode="full")
    assert job.stages[Stage.UPLOAD_YOUTUBE].status == StageStatus.PENDING
    assert job.next_runnable_stage() == Stage.UPLOAD_YOUTUBE
    assert job.options.upload_mode == "full"


def test_fail_and_resume(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("Atomic Habits"), tmp_path / "job4")
    job.start()

    # Complete resolve, then fail on clean_text (extract is skipped).
    job.begin_stage(Stage.RESOLVE_SOURCE)
    job.complete_stage(Stage.RESOLVE_SOURCE)
    job.begin_stage(Stage.CLEAN_TEXT)
    job.fail_stage(Stage.CLEAN_TEXT, "cleaner crashed")

    assert job.status == JobStatus.FAILED
    assert job.is_resumable()
    assert job.next_runnable_stage() == Stage.CLEAN_TEXT

    job.start()
    job.begin_stage(Stage.CLEAN_TEXT)
    job.complete_stage(Stage.CLEAN_TEXT)
    assert job.stages[Stage.CLEAN_TEXT].status == StageStatus.COMPLETED
    assert job.next_runnable_stage() == Stage.CHUNK_TEXT


def test_cannot_begin_stage_when_not_running(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("X"), tmp_path / "job5")
    with pytest.raises(ValueError, match="RUNNING"):
        job.begin_stage(Stage.RESOLVE_SOURCE)


def test_cannot_begin_skipped_stage(tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("X"), tmp_path / "job6")
    job.start()
    with pytest.raises(ValueError, match="skipped"):
        job.begin_stage(Stage.EXTRACT_PDF)
