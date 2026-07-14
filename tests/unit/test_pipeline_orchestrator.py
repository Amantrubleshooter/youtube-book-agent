"""Unit tests for PipelineOrchestrator with in-memory fakes."""

from __future__ import annotations

import wave
from pathlib import Path

import pytest
from PIL import Image

from youtube_book_agent.application.pipeline import PipelineDependencies, PipelineOrchestrator
from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.enums import JobStatus, Stage, StageStatus
from youtube_book_agent.domain.value_objects import (
    BookInput,
    ScriptDocument,
    ScriptSections,
    SeoPackage,
    SourceDocument,
    TextChunk,
)
from youtube_book_agent.infrastructure.persistence import SqliteJobStore


class _MemStore:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}

    def save(self, job: Job) -> None:
        self.jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def list_jobs(self, *, limit: int = 50) -> list[Job]:
        return list(self.jobs.values())[:limit]


class _Resolver:
    def resolve(self, book_input: BookInput, **_kwargs) -> SourceDocument:
        return SourceDocument(
            title=book_input.title or "Unknown",
            text="Core thesis. Key lessons. Practical examples for viewers.",
            origin="llm_summary",
        )


class _Cleaner:
    def clean(self, document: SourceDocument) -> SourceDocument:
        return SourceDocument(
            title=document.title,
            text=document.text.strip(),
            origin=document.origin,
            page_count=document.page_count,
        )


class _Chunker:
    def chunk(self, text: str) -> list[TextChunk]:
        return [
            TextChunk(index=0, text=text, token_estimate=10, start_char=0, end_char=len(text))
        ]


class _ScriptGen:
    def generate(self, *, book_title: str, chunks: list[TextChunk], **_kwargs) -> ScriptDocument:
        sections = ScriptSections(
            hook="What if tiny habits could change everything?",
            introduction=f"Today we explore {book_title}.",
            main_lessons="Lesson one. Lesson two. Lesson three.",
            practical_examples="Try one small change tonight.",
            conclusion="Consistency beats intensity.",
            call_to_action="Like and subscribe for more summaries.",
        )
        return ScriptDocument(
            book_title=book_title,
            sections=sections,
            word_count=40,
        )


class _Tts:
    def synthesize(self, text: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(b"\x00\x00" * 16000)
        return output_path


class _Subs:
    def generate(self, *, script_text: str, audio_path: Path, output_path: Path) -> Path:
        output_path.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nHello\n",
            encoding="utf-8",
        )
        return output_path


class _Video:
    def render(
        self,
        *,
        audio_path: Path,
        subtitles_path: Path,
        background_path: Path,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake-mp4")
        return output_path


class _Thumb:
    def generate(self, *, title: str, book_title: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1280, 720), (20, 20, 20)).save(output_path)
        return output_path


class _Seo:
    def generate(self, *, book_title: str, script: ScriptDocument, **_kwargs) -> SeoPackage:
        return SeoPackage(
            title=f"{book_title} Summary",
            description="A great summary video.",
            tags=(book_title, "book summary"),
            hashtags=("BookSummary",),
        )


class _Upload:
    def __init__(self) -> None:
        self.calls = 0

    def upload(self, *, video_path: Path, thumbnail_path: Path, seo: SeoPackage) -> str:
        self.calls += 1
        return "yt_fake_123"


class _Pdf:
    def extract(self, pdf_path: Path) -> SourceDocument:
        return SourceDocument(title=pdf_path.stem, text="PDF text content here.", origin="pdf", page_count=1)


class _FailingCleaner(_Cleaner):
    def clean(self, document: SourceDocument) -> SourceDocument:
        raise RuntimeError("cleaner boom")


def _deps(tmp_path: Path, *, cleaner=None, uploader=None) -> PipelineDependencies:
    bg = tmp_path / "bg.jpg"
    Image.new("RGB", (64, 64), (10, 10, 10)).save(bg)
    return PipelineDependencies(
        job_store=_MemStore(),
        book_resolver=_Resolver(),
        pdf_extractor=_Pdf(),
        text_cleaner=cleaner or _Cleaner(),
        text_chunker=_Chunker(),
        script_generator=_ScriptGen(),
        tts_engine=_Tts(),
        subtitle_generator=_Subs(),
        video_renderer=_Video(),
        thumbnail_generator=_Thumb(),
        seo_generator=_Seo(),
        youtube_uploader=uploader or _Upload(),
        background_path=bg,
        jobs_dir=tmp_path / "jobs",
    )


def test_run_title_job_to_completion(tmp_path: Path) -> None:
    orch = PipelineOrchestrator(_deps(tmp_path))
    job = orch.create_job(BookInput.from_title("Atomic Habits"))
    finished = orch.run_job(job.id)
    assert finished.status == JobStatus.COMPLETED
    assert finished.stages[Stage.EXTRACT_PDF].status == StageStatus.SKIPPED
    assert finished.artifacts.youtube_video_id == "yt_fake_123"
    assert (finished.artifacts.workspace_dir / "script.json").is_file()
    assert (finished.artifacts.workspace_dir / "video.mp4").is_file()


def test_fail_and_resume(tmp_path: Path) -> None:
    failing_deps = _deps(tmp_path, cleaner=_FailingCleaner())
    orch = PipelineOrchestrator(failing_deps)
    job = orch.create_job(BookInput.from_title("Deep Work"))
    failed = orch.run_job(job.id)
    assert failed.status == JobStatus.FAILED
    assert failed.stages[Stage.CLEAN_TEXT].status == StageStatus.FAILED

    good = PipelineDependencies(
        job_store=failing_deps.job_store,
        book_resolver=_Resolver(),
        pdf_extractor=_Pdf(),
        text_cleaner=_Cleaner(),
        text_chunker=_Chunker(),
        script_generator=_ScriptGen(),
        tts_engine=_Tts(),
        subtitle_generator=_Subs(),
        video_renderer=_Video(),
        thumbnail_generator=_Thumb(),
        seo_generator=_Seo(),
        youtube_uploader=_Upload(),
        background_path=failing_deps.background_path,
        jobs_dir=failing_deps.jobs_dir,
    )
    resumed = PipelineOrchestrator(good).resume_job(job.id)
    assert resumed.status == JobStatus.COMPLETED
    assert resumed.stages[Stage.RESOLVE_SOURCE].status == StageStatus.COMPLETED
    assert resumed.stages[Stage.CLEAN_TEXT].status == StageStatus.COMPLETED


def test_sqlite_backed_resume(tmp_path: Path) -> None:
    store = SqliteJobStore(tmp_path / "jobs.db")
    bg = tmp_path / "bg.jpg"
    Image.new("RGB", (32, 32), (1, 1, 1)).save(bg)
    uploader = _Upload()

    def make_orch(cleaner) -> PipelineOrchestrator:
        return PipelineOrchestrator(
            PipelineDependencies(
                job_store=store,
                book_resolver=_Resolver(),
                pdf_extractor=_Pdf(),
                text_cleaner=cleaner,
                text_chunker=_Chunker(),
                script_generator=_ScriptGen(),
                tts_engine=_Tts(),
                subtitle_generator=_Subs(),
                video_renderer=_Video(),
                thumbnail_generator=_Thumb(),
                seo_generator=_Seo(),
                youtube_uploader=uploader,
                background_path=bg,
                jobs_dir=tmp_path / "jobs",
            )
        )

    job = make_orch(_FailingCleaner()).create_job(BookInput.from_title("Resume SQLite"))
    failed = make_orch(_FailingCleaner()).run_job(job.id)
    assert failed.status == JobStatus.FAILED

    done = make_orch(_Cleaner()).resume_job(job.id)
    assert done.status == JobStatus.COMPLETED
    assert uploader.calls == 1
