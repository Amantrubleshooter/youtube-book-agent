"""Unit tests ensuring ports are structural Protocols."""

from __future__ import annotations

from pathlib import Path

from youtube_book_agent.domain.entities import Job
from youtube_book_agent.domain.ports import JobStore, PdfExtractor, TtsEngine
from youtube_book_agent.domain.value_objects import BookInput, SourceDocument


class _InMemoryJobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def save(self, job: Job) -> None:
        self._jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list_jobs(self, *, limit: int = 50) -> list[Job]:
        return list(self._jobs.values())[:limit]


class _FakePdfExtractor:
    def extract(self, pdf_path: Path) -> SourceDocument:
        return SourceDocument(title=pdf_path.stem, text="hello", origin="pdf", page_count=1)


class _FakeTts:
    def synthesize(self, text: str, output_path: Path) -> Path:
        output_path.write_bytes(b"RIFF")
        return output_path


def test_job_store_protocol_accepts_structural_impl(tmp_path: Path) -> None:
    store: JobStore = _InMemoryJobStore()
    job = Job.create(BookInput.from_title("Test"), tmp_path)
    store.save(job)
    assert store.get(job.id) is job


def test_pdf_and_tts_protocols_accept_structural_impl(tmp_path: Path) -> None:
    extractor: PdfExtractor = _FakePdfExtractor()
    doc = extractor.extract(tmp_path / "book.pdf")
    assert doc.origin == "pdf"

    tts: TtsEngine = _FakeTts()
    out = tmp_path / "out.wav"
    assert tts.synthesize("hi", out) == out
    assert out.exists()
