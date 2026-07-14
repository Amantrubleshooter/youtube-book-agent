"""Domain entities for jobs and stage tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from youtube_book_agent.domain.enums import (
    PIPELINE_ORDER,
    InputType,
    JobStatus,
    Stage,
    StageStatus,
)
from youtube_book_agent.domain.value_objects import BookInput, JobArtifacts, JobOptions


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class StageRecord:
    """Persisted progress for one pipeline stage within a job."""

    stage: Stage
    status: StageStatus = StageStatus.PENDING
    artifact_path: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def mark_running(self) -> None:
        self.status = StageStatus.RUNNING
        self.started_at = _utc_now()
        self.finished_at = None
        self.error_message = None

    def mark_completed(self, *, artifact_path: str | None = None) -> None:
        self.status = StageStatus.COMPLETED
        self.finished_at = _utc_now()
        self.error_message = None
        if artifact_path is not None:
            self.artifact_path = artifact_path

    def mark_failed(self, error_message: str) -> None:
        self.status = StageStatus.FAILED
        self.finished_at = _utc_now()
        self.error_message = error_message

    def mark_skipped(self, *, reason: str | None = None) -> None:
        self.status = StageStatus.SKIPPED
        self.finished_at = _utc_now()
        self.error_message = reason


@dataclass(slots=True)
class Job:
    """Aggregate root for one book → YouTube pipeline run."""

    book_input: BookInput
    artifacts: JobArtifacts
    id: str = field(default_factory=lambda: uuid4().hex)
    status: JobStatus = JobStatus.PENDING
    current_stage: Stage | None = None
    error_message: str | None = None
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    stages: dict[Stage, StageRecord] = field(default_factory=dict)
    options: JobOptions = field(default_factory=JobOptions)

    def __post_init__(self) -> None:
        if not self.stages:
            self.stages = {stage: StageRecord(stage=stage) for stage in PIPELINE_ORDER}
        # Title jobs skip PDF extraction; PDF jobs skip title/LLM resolve.
        if self.book_input.input_type == InputType.TITLE:
            extract = self.stages[Stage.EXTRACT_PDF]
            if extract.status == StageStatus.PENDING:
                extract.mark_skipped(reason="Title input has no PDF to extract")
        elif self.book_input.input_type == InputType.PDF:
            resolve = self.stages[Stage.RESOLVE_SOURCE]
            if resolve.status == StageStatus.PENDING:
                resolve.mark_skipped(reason="PDF input is resolved via extract_pdf")
        # local mode: finish video on disk; user can upload later from UI.
        if self.options.upload_mode == "local":
            upload = self.stages[Stage.UPLOAD_YOUTUBE]
            if upload.status == StageStatus.PENDING and not self.artifacts.youtube_video_id:
                upload.mark_skipped(
                    reason="Upload deferred (local mode) — use Upload from UI when ready"
                )

    @classmethod
    def create(
        cls,
        book_input: BookInput,
        workspace_dir: Path,
        *,
        options: JobOptions | None = None,
    ) -> Job:
        return cls(
            book_input=book_input,
            artifacts=JobArtifacts(workspace_dir=workspace_dir),
            options=options or JobOptions(),
        )

    @property
    def input_type(self) -> InputType:
        return InputType(self.book_input.input_type)

    def touch(self) -> None:
        self.updated_at = _utc_now()

    def start(self) -> None:
        if self.status not in {JobStatus.PENDING, JobStatus.FAILED}:
            raise ValueError(f"Cannot start job in status {self.status}")
        self.status = JobStatus.RUNNING
        self.error_message = None
        if self.current_stage is None:
            self.current_stage = self.next_runnable_stage()
        self.touch()

    def next_runnable_stage(self) -> Stage | None:
        """First stage that is not completed or skipped."""
        for stage in PIPELINE_ORDER:
            record = self.stages[stage]
            if record.status in {StageStatus.COMPLETED, StageStatus.SKIPPED}:
                continue
            return stage
        return None

    def begin_stage(self, stage: Stage) -> StageRecord:
        if self.status != JobStatus.RUNNING:
            raise ValueError("Job must be RUNNING before starting a stage")
        record = self.stages[stage]
        if record.status == StageStatus.SKIPPED:
            raise ValueError(f"Stage {stage} is skipped and cannot run")
        record.mark_running()
        self.current_stage = stage
        self.touch()
        return record

    def complete_stage(self, stage: Stage, *, artifact_path: str | None = None) -> None:
        record = self.stages[stage]
        record.mark_completed(artifact_path=artifact_path)
        self.current_stage = self.next_runnable_stage()
        if self.current_stage is None:
            self.status = JobStatus.COMPLETED
        self.touch()

    def fail_stage(self, stage: Stage, error_message: str) -> None:
        record = self.stages[stage]
        record.mark_failed(error_message)
        self.status = JobStatus.FAILED
        self.current_stage = stage
        self.error_message = error_message
        self.touch()

    def is_resumable(self) -> bool:
        return self.status == JobStatus.FAILED and self.next_runnable_stage() is not None

    def can_upload_now(self) -> bool:
        """True when a finished local video can still be pushed to YouTube."""
        if self.status == JobStatus.RUNNING:
            return False
        if self.artifacts.video_path is None or self.artifacts.thumbnail_path is None:
            return False
        if self.options.upload_mode == "parts":
            if self.artifacts.youtube_part_ids:
                return False
        elif self.artifacts.youtube_video_id:
            return False
        upload = self.stages.get(Stage.UPLOAD_YOUTUBE)
        if upload is None:
            return False
        return self.status in {JobStatus.COMPLETED, JobStatus.FAILED} and upload.status in {
            StageStatus.SKIPPED,
            StageStatus.FAILED,
            StageStatus.PENDING,
        }

    def prepare_deferred_upload(self, *, upload_mode: str | None = None) -> None:
        """Re-open the upload stage after a local-only build."""
        if upload_mode:
            self.options = self.options.with_updates(upload_mode=upload_mode)
        upload = self.stages[Stage.UPLOAD_YOUTUBE]
        upload.status = StageStatus.PENDING
        upload.error_message = None
        upload.artifact_path = None
        upload.started_at = None
        upload.finished_at = None
        self.status = JobStatus.FAILED  # resumable → run_job continues from upload
        self.error_message = None
        self.current_stage = Stage.UPLOAD_YOUTUBE
        self.touch()
