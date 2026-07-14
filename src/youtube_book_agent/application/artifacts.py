"""Read/write pipeline artifacts under a job workspace."""

from __future__ import annotations

import json
from pathlib import Path

from youtube_book_agent.domain.value_objects import (
    ChapterNarration,
    ScriptDocument,
    ScriptSections,
    SeoPackage,
    SourceDocument,
    TextChunk,
)


class ArtifactStore:
    """Filesystem layout for one job's intermediate outputs."""

    def __init__(self, workspace_dir: Path) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)

    @property
    def source_path(self) -> Path:
        return self.workspace_dir / "source.json"

    @property
    def cleaned_path(self) -> Path:
        return self.workspace_dir / "cleaned.json"

    @property
    def chunks_path(self) -> Path:
        return self.workspace_dir / "chunks.json"

    @property
    def script_path(self) -> Path:
        return self.workspace_dir / "script.json"

    @property
    def script_partial_path(self) -> Path:
        return self.workspace_dir / "script.partial.json"

    @property
    def parts_dir(self) -> Path:
        return self.workspace_dir / "parts"

    @property
    def parts_manifest_path(self) -> Path:
        return self.workspace_dir / "parts_manifest.json"

    @property
    def audio_path(self) -> Path:
        return self.workspace_dir / "narration.wav"

    @property
    def subtitles_path(self) -> Path:
        return self.workspace_dir / "subtitles.srt"

    @property
    def video_path(self) -> Path:
        return self.workspace_dir / "video.mp4"

    @property
    def thumbnail_path(self) -> Path:
        return self.workspace_dir / "thumbnail.png"

    @property
    def seo_path(self) -> Path:
        return self.workspace_dir / "seo.json"

    def write_source(self, document: SourceDocument) -> Path:
        payload = {
            "title": document.title,
            "text": document.text,
            "origin": document.origin,
            "page_count": document.page_count,
        }
        self.source_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.source_path

    def read_source(self) -> SourceDocument:
        data = json.loads(self.source_path.read_text(encoding="utf-8"))
        return SourceDocument(
            title=data["title"],
            text=data["text"],
            origin=data["origin"],
            page_count=data.get("page_count"),
        )

    def write_cleaned(self, document: SourceDocument) -> Path:
        payload = {
            "title": document.title,
            "text": document.text,
            "origin": document.origin,
            "page_count": document.page_count,
        }
        self.cleaned_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.cleaned_path

    def read_cleaned(self) -> SourceDocument:
        data = json.loads(self.cleaned_path.read_text(encoding="utf-8"))
        return SourceDocument(
            title=data["title"],
            text=data["text"],
            origin=data["origin"],
            page_count=data.get("page_count"),
        )

    def write_chunks(self, chunks: list[TextChunk]) -> Path:
        payload = [
            {
                "index": c.index,
                "text": c.text,
                "token_estimate": c.token_estimate,
                "start_char": c.start_char,
                "end_char": c.end_char,
            }
            for c in chunks
        ]
        self.chunks_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.chunks_path

    def read_chunks(self) -> list[TextChunk]:
        raw = json.loads(self.chunks_path.read_text(encoding="utf-8"))
        return [
            TextChunk(
                index=item["index"],
                text=item["text"],
                token_estimate=item["token_estimate"],
                start_char=item["start_char"],
                end_char=item["end_char"],
            )
            for item in raw
        ]

    def write_script(self, script: ScriptDocument) -> Path:
        sections_payload: dict[str, object] = {
            "hook": script.sections.hook,
            "introduction": script.sections.introduction,
            "main_lessons": script.sections.main_lessons,
            "practical_examples": script.sections.practical_examples,
            "conclusion": script.sections.conclusion,
            "call_to_action": script.sections.call_to_action,
        }
        if script.sections.chapters:
            sections_payload["chapters"] = [
                {
                    "number": chapter.number,
                    "title": chapter.title,
                    "narration": chapter.narration,
                }
                for chapter in script.sections.chapters
            ]
        payload = {
            "book_title": script.book_title,
            "word_count": script.word_count,
            "sections": sections_payload,
        }
        self.script_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.script_path

    def write_script_partial(self, payload: dict[str, object]) -> Path:
        """Checkpoint mid-generation script progress (survives quota failures)."""
        self.script_partial_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return self.script_partial_path

    def read_script_partial(self) -> dict[str, object] | None:
        if not self.script_partial_path.is_file():
            return None
        data = json.loads(self.script_partial_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        return data

    def clear_script_partial(self) -> None:
        if self.script_partial_path.is_file():
            self.script_partial_path.unlink()

    def script_progress(self) -> dict[str, int | bool] | None:
        """Return narrated/total chapter counts from a partial or final script."""
        partial = self.read_script_partial()
        if partial:
            chapters = partial.get("chapters") or []
            total = int(partial.get("total_chapters") or 0)
            return {
                "narrated": len(chapters) if isinstance(chapters, list) else 0,
                "total": total,
                "complete": bool(partial.get("complete")),
            }
        if self.script_path.is_file():
            script = self.read_script()
            total = len(script.sections.chapters)
            return {"narrated": total, "total": total, "complete": True}
        return None

    def read_script(self) -> ScriptDocument:
        data = json.loads(self.script_path.read_text(encoding="utf-8"))
        raw_sections = data["sections"]
        chapters_raw = raw_sections.get("chapters") or []
        chapters = tuple(
            ChapterNarration(
                number=int(item["number"]),
                title=str(item["title"]),
                narration=str(item["narration"]),
            )
            for item in chapters_raw
        )
        sections = ScriptSections(
            hook=raw_sections["hook"],
            introduction=raw_sections["introduction"],
            main_lessons=raw_sections.get("main_lessons") or "",
            practical_examples=raw_sections.get("practical_examples") or "",
            conclusion=raw_sections["conclusion"],
            call_to_action=raw_sections["call_to_action"],
            chapters=chapters,
        )
        return ScriptDocument(
            book_title=data["book_title"],
            sections=sections,
            word_count=data["word_count"],
        )

    def write_seo(self, seo: SeoPackage) -> Path:
        payload = {
            "title": seo.title,
            "description": seo.description,
            "tags": list(seo.tags),
            "hashtags": list(seo.hashtags),
        }
        self.seo_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.seo_path

    def read_seo(self) -> SeoPackage:
        data = json.loads(self.seo_path.read_text(encoding="utf-8"))
        return SeoPackage(
            title=data["title"],
            description=data["description"],
            tags=tuple(data.get("tags") or ()),
            hashtags=tuple(data.get("hashtags") or ()),
        )
