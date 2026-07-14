"""SQLite implementation of the JobStore port."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from youtube_book_agent.domain.entities import Job, StageRecord
from youtube_book_agent.domain.enums import PIPELINE_ORDER, InputType, JobStatus, Stage, StageStatus
from youtube_book_agent.domain.value_objects import BookInput, JobArtifacts, JobOptions

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")

_ARTIFACT_PATH_FIELDS = (
    "source_text_path",
    "cleaned_text_path",
    "chunks_path",
    "script_path",
    "audio_path",
    "subtitles_path",
    "video_path",
    "thumbnail_path",
    "seo_path",
    "parts_manifest_path",
)


def _dt_to_db(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _dt_from_db(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _path_to_db(value: Path | None) -> str | None:
    if value is None:
        return None
    return str(value)


def _path_from_db(value: str | None) -> Path | None:
    if value is None:
        return None
    return Path(value)


def _artifacts_to_json(artifacts: JobArtifacts) -> str:
    payload: dict[str, Any] = {
        "workspace_dir": str(artifacts.workspace_dir),
        "youtube_video_id": artifacts.youtube_video_id,
        "youtube_part_ids": list(artifacts.youtube_part_ids),
    }
    for name in _ARTIFACT_PATH_FIELDS:
        path = getattr(artifacts, name)
        payload[name] = str(path) if path is not None else None
    return json.dumps(payload)


def _artifacts_from_json(raw: str, *, workspace_fallback: str) -> JobArtifacts:
    data = json.loads(raw) if raw else {}
    workspace = Path(data.get("workspace_dir") or workspace_fallback)
    part_ids = data.get("youtube_part_ids") or ()
    kwargs: dict[str, Any] = {
        "workspace_dir": workspace,
        "youtube_video_id": data.get("youtube_video_id"),
        "youtube_part_ids": tuple(str(x) for x in part_ids),
    }
    for name in _ARTIFACT_PATH_FIELDS:
        kwargs[name] = _path_from_db(data.get(name))
    return JobArtifacts(**kwargs)


class SqliteJobStore:
    """Durable job + stage persistence with WAL mode for safer concurrent reads."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @property
    def database_path(self) -> Path:
        return self._database_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._database_path, detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _initialize(self) -> None:
        schema = _SCHEMA_PATH.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(schema)
            # Migrate DBs created before options_json existed.
            cols = {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            if "options_json" not in cols:
                conn.execute(
                    "ALTER TABLE jobs ADD COLUMN options_json TEXT NOT NULL DEFAULT '{}'"
                )
            conn.commit()

    def save(self, job: Job) -> None:
        """Insert or update a job and replace its stage rows atomically."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    id, input_type, pdf_path, title, status, current_stage,
                    error_message, workspace_dir, artifacts_json, options_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    input_type = excluded.input_type,
                    pdf_path = excluded.pdf_path,
                    title = excluded.title,
                    status = excluded.status,
                    current_stage = excluded.current_stage,
                    error_message = excluded.error_message,
                    workspace_dir = excluded.workspace_dir,
                    artifacts_json = excluded.artifacts_json,
                    options_json = excluded.options_json,
                    updated_at = excluded.updated_at
                """,
                (
                    job.id,
                    job.book_input.input_type,
                    _path_to_db(job.book_input.pdf_path),
                    job.book_input.title,
                    job.status.value,
                    job.current_stage.value if job.current_stage else None,
                    job.error_message,
                    str(job.artifacts.workspace_dir),
                    _artifacts_to_json(job.artifacts),
                    json.dumps(job.options.to_dict()),
                    _dt_to_db(job.created_at),
                    _dt_to_db(job.updated_at),
                ),
            )
            conn.execute("DELETE FROM job_stages WHERE job_id = ?", (job.id,))
            conn.executemany(
                """
                INSERT INTO job_stages (
                    job_id, stage, status, artifact_path, error_message, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        job.id,
                        stage.value,
                        record.status.value,
                        record.artifact_path,
                        record.error_message,
                        _dt_to_db(record.started_at),
                        _dt_to_db(record.finished_at),
                    )
                    for stage, record in job.stages.items()
                ],
            )
            conn.commit()

    def get(self, job_id: str) -> Job | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            stage_rows = conn.execute(
                "SELECT * FROM job_stages WHERE job_id = ? ORDER BY stage",
                (job_id,),
            ).fetchall()
        return self._row_to_job(row, stage_rows)

    def list_jobs(self, *, limit: int = 50) -> list[Job]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            jobs: list[Job] = []
            for row in rows:
                stage_rows = conn.execute(
                    "SELECT * FROM job_stages WHERE job_id = ?",
                    (row["id"],),
                ).fetchall()
                jobs.append(self._row_to_job(row, stage_rows))
        return jobs

    def _row_to_job(self, row: sqlite3.Row, stage_rows: list[sqlite3.Row]) -> Job:
        input_type = InputType(row["input_type"])
        if input_type is InputType.PDF:
            book_input = BookInput.from_pdf(Path(row["pdf_path"]))
        else:
            book_input = BookInput.from_title(row["title"])

        artifacts = _artifacts_from_json(
            row["artifacts_json"],
            workspace_fallback=row["workspace_dir"],
        )

        stages: dict[Stage, StageRecord] = {
            stage: StageRecord(stage=stage) for stage in PIPELINE_ORDER
        }
        for stage_row in stage_rows:
            stage = Stage(stage_row["stage"])
            stages[stage] = StageRecord(
                stage=stage,
                status=StageStatus(stage_row["status"]),
                artifact_path=stage_row["artifact_path"],
                error_message=stage_row["error_message"],
                started_at=_dt_from_db(stage_row["started_at"]),
                finished_at=_dt_from_db(stage_row["finished_at"]),
            )

        current_raw = row["current_stage"]
        current_stage = Stage(current_raw) if current_raw else None

        created_at = _dt_from_db(row["created_at"])
        updated_at = _dt_from_db(row["updated_at"])
        if created_at is None or updated_at is None:
            raise ValueError(f"Job {row['id']} has missing timestamps")

        # Pass pre-built stages so __post_init__ does not reset progress.
        # Title skip is only applied when EXTRACT_PDF is still PENDING.
        options_raw = row["options_json"] if "options_json" in row.keys() else "{}"
        options = JobOptions.from_dict(json.loads(options_raw or "{}"))

        return Job(
            id=row["id"],
            book_input=book_input,
            artifacts=artifacts,
            status=JobStatus(row["status"]),
            current_stage=current_stage,
            error_message=row["error_message"],
            created_at=created_at,
            updated_at=updated_at,
            stages=stages,
            options=options,
        )
