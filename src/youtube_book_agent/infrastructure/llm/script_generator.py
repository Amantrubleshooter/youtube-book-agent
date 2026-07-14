"""Generate a chapter-wise YouTube audiobook narration script."""

from __future__ import annotations

import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Callable

from youtube_book_agent.domain.value_objects import (
    ChapterNarration,
    ScriptDocument,
    ScriptSections,
    TextChunk,
)
from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError
from youtube_book_agent.infrastructure.text.chapter_splitter import SourceChapter, split_into_chapters
from youtube_book_agent.infrastructure.tts.voices import word_targets_for_minutes

logger = logging.getLogger(__name__)

_BATCH_SIZE = 3
_MAX_CHAPTER_CHARS = 5_500

CheckpointSaver = Callable[[dict[str, object]], None]

_SYSTEM_AUDIOBOOK_EN = (
    "You are a warm YouTube audiobook narrator in the style of popular long-form "
    "audiobook channels (calm, cinematic, continuous spoken storytelling). "
    "Write ORIGINAL narration that sounds like a real audiobook host: short clear "
    "sentences, rhetorical questions, soft pauses, emotional flow, and bridges "
    "between ideas — NOT a bullet summary or tip list. "
    "Phrases like 'Here's the truth.', 'Think about it.', and 'And from here…' "
    "are welcome when natural. "
    "A listener should understand the whole idea of each chapter. "
    "Never copy copyrighted book text verbatim; retell in your own spoken words. "
    "Respond with JSON only (no markdown fences)."
)

_SYSTEM_AUDIOBOOK_HI = (
    "आप एक गर्मजोशी भरे YouTube ऑडियोबुक कथावाचक हैं। "
    "अध्याय-दर-अध्याय मूल कथात्मक स्क्रिप्ट लिखें — बुलेट सारांश नहीं। "
    "देवनागरी में। कॉपीराइट पाठ शब्दशः न लिखें। केवल JSON।"
)

_FRAME_PROMPT = """\
Create the opening and closing for a YouTube AUDIOBOOK-STYLE walkthrough of "{book_title}".

Language: {language_instruction}

This book has {chapter_count} chapters. The video will narrate EVERY chapter in order,
like a condensed audiobook (not a short tips summary).

Return ONLY JSON with:
- "hook": 3–5 spoken sentences inviting the listener into the full story/journey
- "introduction": 1–2 short paragraphs setting characters/world/theme, ending by saying
  we will go chapter by chapter through the whole book
- "conclusion": closing reflection after all chapters
- "call_to_action": natural like/subscribe/comment

Tone: calm, cinematic, continuous — like a real audiobook host.

Book opening excerpt:
{opening_excerpt}

Book ending excerpt:
{ending_excerpt}
"""

_CHAPTER_BATCH_PROMPT = """\
Continue the YouTube AUDIOBOOK narration for "{book_title}".

Language: {language_instruction}

Write spoken narration for the following chapters ONLY.
Style (critical — match long YouTube audiobook channels):
- Continuous storytelling voice (not "key takeaways" / tip-list tone)
- Soft bridges into each chapter (e.g. "And from here, the story moves to…")
- Cover the WHOLE idea of the chapter so a listener who never read the book still follows
- Emotional and concrete: people, places, turning points, feelings
- Condensed audiobook: shorter than the full chapter text, but complete in meaning
- About {min_words}–{max_words} words PER chapter
- Do NOT skip any chapter in this batch
- Do NOT invent major events absent from the source

Previous chapter (for continuity): {previous_title}

Return ONLY JSON:
{{
  "chapters": [
    {{"number": <int>, "title": "<short title>", "narration": "<spoken audiobook text>"}}
  ]
}}

CHAPTER SOURCES:
{chapter_sources}
"""


class LlmScriptGenerator:
    """Chapter-wise audiobook script generator (multi-pass for full PDFs)."""

    def __init__(
        self,
        llm: LlmClient,
        *,
        max_source_chars: int = 20_000,
        chapter_batch_size: int = _BATCH_SIZE,
    ) -> None:
        if max_source_chars < 500:
            raise ValueError("max_source_chars must be >= 500")
        if chapter_batch_size < 1:
            raise ValueError("chapter_batch_size must be >= 1")
        self._llm = llm
        self._max_source_chars = max_source_chars
        self._batch_size = chapter_batch_size

    def generate(
        self,
        *,
        book_title: str,
        chunks: list[TextChunk],
        language: str = "english",
        target_minutes: int = 6,
        full_text: str | None = None,
        checkpoint_path: Path | None = None,
        on_checkpoint: CheckpointSaver | None = None,
    ) -> ScriptDocument:
        title = book_title.strip()
        if not title:
            raise ValueError("book_title must not be empty")
        if not chunks and not (full_text and full_text.strip()):
            raise ValueError("chunks must not be empty")
        if language not in {"english", "hindi"}:
            raise ValueError(f"Unsupported language: {language}")

        source_text = (full_text or "").strip() or self._build_source(chunks)
        detected = split_into_chapters(source_text)

        save_ckpt = on_checkpoint
        if save_ckpt is None and checkpoint_path is not None:

            def save_ckpt(payload: dict[str, object]) -> None:
                checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                checkpoint_path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

        if len(detected) >= 3:
            return self._generate_full_chapter_walkthrough(
                title=title,
                chapters=detected,
                language=language,
                target_minutes=target_minutes,
                checkpoint_path=checkpoint_path,
                on_checkpoint=save_ckpt,
            )

        # Title-brief / short sources: single-pass chapter JSON (best effort).
        return self._generate_single_pass_from_brief(
            title=title,
            source=source_text[: self._max_source_chars],
            language=language,
            target_minutes=target_minutes,
        )

    def _generate_full_chapter_walkthrough(
        self,
        *,
        title: str,
        chapters: list[SourceChapter],
        language: str,
        target_minutes: int,
        checkpoint_path: Path | None = None,
        on_checkpoint: CheckpointSaver | None = None,
    ) -> ScriptDocument:
        # Real audiobook coverage needs ~1+ minute per chapter minimum.
        scaled_minutes = max(target_minutes, int(math.ceil(len(chapters) * 1.0)))
        min_words, max_words = word_targets_for_minutes(scaled_minutes, language=language)
        per_min = max(90, min_words // max(len(chapters), 1))
        per_max = max(per_min + 40, max_words // max(len(chapters), 1))

        language_instruction, system = self._language_bits(language)
        opening = chapters[0].text[:1_800]
        ending = chapters[-1].text[:1_800]

        existing = _load_checkpoint(checkpoint_path)
        narrated: list[ChapterNarration] = []
        start_index = 0
        hook = ""
        introduction = ""
        conclusion = ""
        call_to_action = ""
        previous_title = "the beginning of the book"

        if existing and int(existing.get("total_chapters") or 0) == len(chapters):
            frame = existing.get("frame") or {}
            if isinstance(frame, dict) and frame.get("hook"):
                hook = str(frame.get("hook") or "").strip()
                introduction = str(frame.get("introduction") or "").strip()
                conclusion = str(frame.get("conclusion") or "").strip()
                call_to_action = str(frame.get("call_to_action") or "").strip()
            prior = _parse_chapters(existing.get("chapters"))
            if prior:
                narrated = list(prior)
                start_index = int(existing.get("next_chapter_index") or len(narrated))
                start_index = max(0, min(start_index, len(chapters)))
                if start_index < len(narrated):
                    start_index = len(narrated)
                if narrated:
                    previous_title = narrated[-1].title
                logger.info(
                    "Resuming script checkpoint at chapter index %s/%s for %r",
                    start_index,
                    len(chapters),
                    title,
                    extra={"stage": "generate_script", "job_id": "-"},
                )

        if not hook:
            frame_prompt = _FRAME_PROMPT.format(
                book_title=title,
                language_instruction=language_instruction,
                chapter_count=len(chapters),
                opening_excerpt=opening,
                ending_excerpt=ending,
            )
            frame_raw = self._llm.generate(frame_prompt, system=system)
            frame = _loads_json_object(frame_raw)
            hook = _require_str(frame, "hook")
            introduction = _require_str(frame, "introduction")
            conclusion = _require_str(frame, "conclusion")
            call_to_action = _require_str(frame, "call_to_action")
            _save_progress(
                on_checkpoint,
                title=title,
                total=len(chapters),
                next_index=0,
                frame={
                    "hook": hook,
                    "introduction": introduction,
                    "conclusion": conclusion,
                    "call_to_action": call_to_action,
                },
                chapters=narrated,
                complete=False,
            )

        for batch_start in range(start_index, len(chapters), self._batch_size):
            batch = chapters[batch_start : batch_start + self._batch_size]
            chapter_sources = []
            for chapter in batch:
                body = chapter.text[:_MAX_CHAPTER_CHARS]
                if len(chapter.text) > _MAX_CHAPTER_CHARS:
                    body += "\n...[chapter truncated for length]"
                chapter_sources.append(
                    f"--- Chapter {chapter.number}: {chapter.title} ---\n{body}"
                )
            prompt = _CHAPTER_BATCH_PROMPT.format(
                book_title=title,
                language_instruction=language_instruction,
                min_words=per_min,
                max_words=per_max,
                previous_title=previous_title,
                chapter_sources="\n\n".join(chapter_sources),
            )
            raw = self._llm.generate(prompt, system=system)
            data = _loads_json_object(raw)
            batch_chapters = _parse_chapters(data.get("chapters"))
            if not batch_chapters:
                for chapter in batch:
                    batch_chapters = batch_chapters + (
                        ChapterNarration(
                            number=chapter.number,
                            title=chapter.title,
                            narration=_fallback_narration(chapter),
                        ),
                    )
            aligned = _align_batch(batch, batch_chapters)
            narrated.extend(aligned)
            previous_title = aligned[-1].title if aligned else previous_title
            next_index = batch_start + len(batch)
            _save_progress(
                on_checkpoint,
                title=title,
                total=len(chapters),
                next_index=next_index,
                frame={
                    "hook": hook,
                    "introduction": introduction,
                    "conclusion": conclusion,
                    "call_to_action": call_to_action,
                },
                chapters=narrated,
                complete=False,
            )
            logger.info(
                "Narrated chapters %s–%s of %s for %r",
                batch[0].number,
                batch[-1].number,
                len(chapters),
                title,
                extra={"stage": "generate_script", "job_id": "-"},
            )

        sections = ScriptSections(
            hook=hook,
            introduction=introduction,
            main_lessons="\n\n".join(
                f"Chapter {c.number}. {c.title}.\n{c.narration}" for c in narrated
            ),
            practical_examples="",
            conclusion=conclusion,
            call_to_action=call_to_action,
            chapters=tuple(narrated),
        )
        narration = sections.as_narration()
        word_count = _word_count(narration)
        if word_count < 80:
            raise LlmError(
                f"Generated script is too short ({word_count} words); expected full chapter walkthrough"
            )
        if len(narrated) < len(chapters):
            logger.warning(
                "Only narrated %s/%s detected chapters for %r",
                len(narrated),
                len(chapters),
                title,
            )

        _save_progress(
            on_checkpoint,
            title=title,
            total=len(chapters),
            next_index=len(chapters),
            frame={
                "hook": hook,
                "introduction": introduction,
                "conclusion": conclusion,
                "call_to_action": call_to_action,
            },
            chapters=narrated,
            complete=True,
        )

        logger.info(
            "Generated full audiobook script for %r via %s (%s words, %s/%s chapters, ~%s min target)",
            title,
            self._llm.provider_name,
            word_count,
            len(narrated),
            len(chapters),
            scaled_minutes,
            extra={"stage": "generate_script", "job_id": "-"},
        )
        return ScriptDocument(book_title=title, sections=sections, word_count=word_count)

    def _generate_single_pass_from_brief(
        self,
        *,
        title: str,
        source: str,
        language: str,
        target_minutes: int,
    ) -> ScriptDocument:
        """Best-effort single JSON call when no PDF chapter markers exist."""
        min_words, max_words = word_targets_for_minutes(target_minutes, language=language)
        max_minutes = target_minutes + 2
        language_instruction, system = self._language_bits(language)
        assumed = max(6, min(20, target_minutes + 4))
        words_per = max(100, min_words // assumed)
        words_per_max = max(words_per + 40, max_words // assumed)

        prompt = f"""\
Write a YouTube AUDIOBOOK-STYLE script for "{title}".

Language: {language_instruction}

Style like long YouTube audiobook channels: continuous spoken storytelling, soft chapter
bridges, not a short tip summary. Cover the book's real chapter structure when known.

Return ONLY JSON with hook, introduction, chapters (array of number/title/narration),
conclusion, call_to_action.

Each chapter narration ~{words_per}–{words_per_max} words.
Total target: {target_minutes}–{max_minutes} minutes (~{min_words}–{max_words} words).
Include as many real chapters as possible (prefer completeness).

SOURCE:
{source}
"""
        raw = self._llm.generate(prompt, system=system)
        sections = self._parse_sections_flexible(raw)
        narration = sections.as_narration()
        word_count = _word_count(narration)
        if word_count < 50:
            raise LlmError(
                f"Generated script is too short ({word_count} words); expected a full narration"
            )
        return ScriptDocument(book_title=title, sections=sections, word_count=word_count)

    def _language_bits(self, language: str) -> tuple[str, str]:
        if language == "hindi":
            return (
                "Write ENTIRELY in natural Hindi (Devanagari). Keep English names as needed.",
                _SYSTEM_AUDIOBOOK_HI,
            )
        return (
            "Write ENTIRELY in clear English for an Indian audience, warm audiobook tone.",
            _SYSTEM_AUDIOBOOK_EN,
        )

    def _build_source(self, chunks: list[TextChunk]) -> str:
        parts: list[str] = []
        total = 0
        for chunk in sorted(chunks, key=lambda c: c.index):
            header = f"[Chunk {chunk.index}]\n"
            body = chunk.text.strip()
            block = header + body
            if total + len(block) > self._max_source_chars:
                remaining = self._max_source_chars - total - len(header)
                if remaining > 200:
                    parts.append(header + body[:remaining] + "\n...[truncated]")
                break
            parts.append(block)
            total += len(block) + 2
        return "\n\n".join(parts)

    def _parse_sections_flexible(self, raw: str) -> ScriptSections:
        data = _loads_json_object(raw)
        hook = _require_str(data, "hook")
        introduction = _require_str(data, "introduction")
        conclusion = _require_str(data, "conclusion")
        call_to_action = _require_str(data, "call_to_action")
        chapters = _parse_chapters(data.get("chapters"))
        if chapters:
            joined = "\n\n".join(
                f"Chapter {c.number}. {c.title}.\n{c.narration}" for c in chapters
            )
            return ScriptSections(
                hook=hook,
                introduction=introduction,
                main_lessons=joined,
                practical_examples="",
                conclusion=conclusion,
                call_to_action=call_to_action,
                chapters=chapters,
            )
        main = data.get("main_lessons")
        practical = data.get("practical_examples")
        if not isinstance(main, str) or not main.strip():
            raise LlmError("Script JSON missing chapters array (or legacy main_lessons)")
        return ScriptSections(
            hook=hook,
            introduction=introduction,
            main_lessons=main.strip(),
            practical_examples=str(practical or "").strip(),
            conclusion=conclusion,
            call_to_action=call_to_action,
            chapters=(),
        )


def _save_progress(
    on_checkpoint: CheckpointSaver | None,
    *,
    title: str,
    total: int,
    next_index: int,
    frame: dict[str, str],
    chapters: list[ChapterNarration],
    complete: bool,
) -> None:
    if on_checkpoint is None:
        return
    payload: dict[str, object] = {
        "book_title": title,
        "complete": complete,
        "total_chapters": total,
        "next_chapter_index": next_index,
        "frame": frame,
        "chapters": [
            {"number": c.number, "title": c.title, "narration": c.narration}
            for c in chapters
        ],
    }
    on_checkpoint(payload)


def _load_checkpoint(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _align_batch(
    expected: list[SourceChapter],
    got: tuple[ChapterNarration, ...],
) -> list[ChapterNarration]:
    by_number = {c.number: c for c in got}
    aligned: list[ChapterNarration] = []
    for source in expected:
        match = by_number.get(source.number)
        if match is not None:
            aligned.append(
                ChapterNarration(
                    number=source.number,
                    title=source.title or match.title,
                    narration=match.narration,
                )
            )
        elif got:
            idx = len(aligned)
            if idx < len(got):
                aligned.append(
                    ChapterNarration(
                        number=source.number,
                        title=source.title,
                        narration=got[idx].narration,
                    )
                )
            else:
                aligned.append(
                    ChapterNarration(
                        number=source.number,
                        title=source.title,
                        narration=_fallback_narration(source),
                    )
                )
        else:
            aligned.append(
                ChapterNarration(
                    number=source.number,
                    title=source.title,
                    narration=_fallback_narration(source),
                )
            )
    return aligned


def _fallback_narration(chapter: SourceChapter) -> str:
    excerpt = re.sub(r"\s+", " ", chapter.text)[:900].strip()
    return (
        f"And now we move into chapter {chapter.number}, {chapter.title}. "
        f"In this part of the story, {excerpt}"
    )


def _parse_chapters(value: object) -> tuple[ChapterNarration, ...]:
    if not isinstance(value, list) or not value:
        return ()
    chapters: list[ChapterNarration] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise LlmError(f"chapters[{index}] must be an object")
        number_raw = item.get("number", index)
        try:
            number = int(number_raw)
        except (TypeError, ValueError) as exc:
            raise LlmError(f"chapters[{index}].number must be an integer") from exc
        title = item.get("title")
        narration = item.get("narration")
        if not isinstance(title, str) or not title.strip():
            raise LlmError(f"chapters[{index}].title must be a non-empty string")
        if not isinstance(narration, str) or not narration.strip():
            raise LlmError(f"chapters[{index}].narration must be a non-empty string")
        chapters.append(
            ChapterNarration(number=number, title=title.strip(), narration=narration.strip())
        )
    return tuple(chapters)


def _require_str(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LlmError(f"Script section {key!r} must be a non-empty string")
    return value.strip()


def _word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text))


def _loads_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if not text:
        raise LlmError("LLM returned an empty script response")

    fence = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE).search(text)
    if fence:
        text = fence.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise LlmError("LLM script response was not valid JSON") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LlmError("LLM script response was not valid JSON") from exc

    if not isinstance(data, dict):
        raise LlmError("LLM script JSON must be an object")
    return data
