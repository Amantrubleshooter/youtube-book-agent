"""Unit tests for SqliteJobStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.enums import JobStatus, Stage, StageStatus
from youtube_book_agent.domain.ports import JobStore
from youtube_book_agent.domain.value_objects import BookInput
from youtube_book_agent.infrastructure.persistence import SqliteJobStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteJobStore:
    return SqliteJobStore(tmp_path / "jobs.db")


def test_sqlite_job_store_satisfies_protocol(store: SqliteJobStore) -> None:
    assert isinstance(store, JobStore)


def test_save_and_get_round_trip_title_job(store: SqliteJobStore, tmp_path: Path) -> None:
    workspace = tmp_path / "jobs" / "abc"
    workspace.mkdir(parents=True)
    job = Job.create(BookInput.from_title("Atomic Habits"), workspace)
    job.start()
    job.begin_stage(Stage.RESOLVE_SOURCE)
    job.complete_stage(Stage.RESOLVE_SOURCE, artifact_path=str(workspace / "source.txt"))
    job.artifacts = job.artifacts.with_updates(source_text_path=workspace / "source.txt")

    store.save(job)
    loaded = store.get(job.id)

    assert loaded is not None
    assert loaded.id == job.id
    assert loaded.book_input.title == "Atomic Habits"
    assert loaded.status == JobStatus.RUNNING
    assert loaded.stages[Stage.EXTRACT_PDF].status == StageStatus.SKIPPED
    assert loaded.stages[Stage.RESOLVE_SOURCE].status == StageStatus.COMPLETED
    assert loaded.stages[Stage.RESOLVE_SOURCE].artifact_path == str(workspace / "source.txt")
    assert loaded.artifacts.source_text_path == workspace / "source.txt"
    assert loaded.next_runnable_stage() == Stage.CLEAN_TEXT


def test_save_and_get_pdf_job(store: SqliteJobStore, tmp_path: Path) -> None:
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF")
    job = Job.create(BookInput.from_pdf(pdf), tmp_path / "ws")
    store.save(job)
    loaded = store.get(job.id)
    assert loaded is not None
    assert loaded.book_input.input_type == "pdf"
    assert loaded.book_input.pdf_path == pdf
    assert loaded.stages[Stage.EXTRACT_PDF].status == StageStatus.PENDING


def test_get_missing_returns_none(store: SqliteJobStore) -> None:
    assert store.get("does-not-exist") is None


def test_update_overwrites_job_and_stages(store: SqliteJobStore, tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("Deep Work"), tmp_path / "ws")
    store.save(job)

    job.start()
    job.begin_stage(Stage.RESOLVE_SOURCE)
    job.fail_stage(Stage.RESOLVE_SOURCE, "ollama down")
    store.save(job)

    loaded = store.get(job.id)
    assert loaded is not None
    assert loaded.status == JobStatus.FAILED
    assert loaded.error_message == "ollama down"
    assert loaded.stages[Stage.RESOLVE_SOURCE].status == StageStatus.FAILED
    assert loaded.is_resumable()


def test_list_jobs_newest_first(store: SqliteJobStore, tmp_path: Path) -> None:
    first = Job.create(BookInput.from_title("First"), tmp_path / "a")
    store.save(first)
    second = Job.create(BookInput.from_title("Second"), tmp_path / "b")
    store.save(second)

    jobs = store.list_jobs(limit=10)
    assert [j.book_input.title for j in jobs] == ["Second", "First"]


def test_list_jobs_respects_limit(store: SqliteJobStore, tmp_path: Path) -> None:
    for i in range(3):
        store.save(Job.create(BookInput.from_title(f"Book {i}"), tmp_path / f"j{i}"))
    assert len(store.list_jobs(limit=2)) == 2


def test_list_jobs_rejects_invalid_limit(store: SqliteJobStore) -> None:
    with pytest.raises(ValueError):
        store.list_jobs(limit=0)


def test_resume_after_reload(store: SqliteJobStore, tmp_path: Path) -> None:
    job = Job.create(BookInput.from_title("Resume Me"), tmp_path / "ws")
    job.start()
    job.begin_stage(Stage.RESOLVE_SOURCE)
    job.complete_stage(Stage.RESOLVE_SOURCE)
    job.begin_stage(Stage.CLEAN_TEXT)
    job.fail_stage(Stage.CLEAN_TEXT, "boom")
    store.save(job)

    loaded = store.get(job.id)
    assert loaded is not None
    loaded.start()
    loaded.begin_stage(Stage.CLEAN_TEXT)
    loaded.complete_stage(Stage.CLEAN_TEXT)
    store.save(loaded)

    again = store.get(job.id)
    assert again is not None
    assert again.stages[Stage.CLEAN_TEXT].status == StageStatus.COMPLETED
    assert again.next_runnable_stage() == Stage.CHUNK_TEXT
