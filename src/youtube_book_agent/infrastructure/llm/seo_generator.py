"""Generate YouTube SEO metadata from a book script."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from youtube_book_agent.domain.value_objects import ScriptDocument, SeoPackage
from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError

logger = logging.getLogger(__name__)

_YOUTUBE_TITLE_MAX = 100
_YOUTUBE_TAG_MAX = 500  # total tags character budget (approx YouTube limit)
_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)

_SYSTEM_PROMPT = (
    "You are a YouTube SEO specialist for educational book-summary channels. "
    "Write click-worthy but honest metadata. Never use misleading clickbait. "
    "Respond with JSON only (no markdown fences, no commentary)."
)

_USER_PROMPT_TEMPLATE = """\
Create YouTube SEO metadata for a CHAPTER-WISE audiobook-style book summary video about "{book_title}".

Language: {language_instruction}

Script excerpt (for context):
{script_excerpt}

Return ONLY a JSON object with:
- "title": string, <= 100 characters, curiosity + value, mention audiobook/chapter summary if it fits
- "description": string, 2–4 short paragraphs + a chapter-style outline if useful,
  end with a short subscribe line
- "tags": array of 8–15 short strings (no #)
- "hashtags": array of 3–5 strings WITHOUT the # prefix (e.g. "AtomicHabits")

Rules:
- Title must be under 100 characters
- Tags should mix broad + specific terms (audiobook, chapter summary, book name)
- No fake claims, no all-caps spam
"""


class LlmSeoGenerator:
    """SeoGenerator adapter backed by an ``LlmClient``."""

    def __init__(self, llm: LlmClient, *, max_script_chars: int = 2_500) -> None:
        if max_script_chars < 200:
            raise ValueError("max_script_chars must be >= 200")
        self._llm = llm
        self._max_script_chars = max_script_chars

    def generate(
        self,
        *,
        book_title: str,
        script: ScriptDocument,
        language: str = "english",
    ) -> SeoPackage:
        title = book_title.strip()
        if not title:
            raise ValueError("book_title must not be empty")
        if language not in {"english", "hindi"}:
            raise ValueError(f"Unsupported language: {language}")

        excerpt = script.sections.as_narration().strip()
        if len(excerpt) > self._max_script_chars:
            excerpt = excerpt[: self._max_script_chars].rstrip() + "\n...[truncated]"

        if language == "hindi":
            language_instruction = (
                "Write title/description primarily in Hindi (Devanagari). "
                "Tags may mix Hindi transliteration and English discovery terms."
            )
        else:
            language_instruction = "Write title/description in clear English."

        prompt = _USER_PROMPT_TEMPLATE.format(
            book_title=title,
            language_instruction=language_instruction,
            script_excerpt=excerpt,
        )
        try:
            raw = self._llm.generate(prompt, system=_SYSTEM_PROMPT)
        except LlmError:
            logger.exception(
                "SEO generation failed via %s",
                self._llm.provider_name,
                extra={"stage": "generate_seo", "job_id": "-"},
            )
            raise

        package = self._parse_seo(raw, book_title=title)
        logger.info(
            "Generated SEO for %r via %s (title=%s chars, tags=%s)",
            title,
            self._llm.provider_name,
            len(package.title),
            len(package.tags),
            extra={"stage": "generate_seo", "job_id": "-"},
        )
        return package

    def _parse_seo(self, raw: str, *, book_title: str) -> SeoPackage:
        data = _loads_json_object(raw)

        title = data.get("title")
        description = data.get("description")
        if not isinstance(title, str) or not title.strip():
            raise LlmError("SEO JSON missing non-empty 'title'")
        if not isinstance(description, str) or not description.strip():
            raise LlmError("SEO JSON missing non-empty 'description'")

        title = _fit_title(title.strip(), fallback_book=book_title)
        description = description.strip()
        tags = _normalize_tags(data.get("tags"))
        hashtags = _normalize_hashtags(data.get("hashtags"))

        if not tags:
            tags = _default_tags(book_title)
        if not hashtags:
            hashtags = _default_hashtags(book_title)

        tags = _fit_tag_budget(tags)
        return SeoPackage(
            title=title,
            description=description,
            tags=tuple(tags),
            hashtags=tuple(hashtags),
        )


def _fit_title(title: str, *, fallback_book: str) -> str:
    if len(title) <= _YOUTUBE_TITLE_MAX:
        return title
    trimmed = title[:_YOUTUBE_TITLE_MAX].rstrip()
    if " " in trimmed:
        trimmed = trimmed.rsplit(" ", 1)[0].rstrip(" -|:;,.")
    if not trimmed:
        trimmed = f"{fallback_book} Summary"[:_YOUTUBE_TITLE_MAX]
    return trimmed


def _normalize_tags(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    tags: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        tag = item.strip().lstrip("#")
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag)
    return tags


def _normalize_hashtags(value: object) -> list[str]:
    tags = _normalize_tags(value)
    # YouTube description hashtags: alphanumeric-ish, no spaces.
    cleaned: list[str] = []
    for tag in tags:
        compact = re.sub(r"[^A-Za-z0-9]", "", tag)
        if compact:
            cleaned.append(compact)
    return cleaned[:5]


def _default_tags(book_title: str) -> list[str]:
    return [
        book_title,
        f"{book_title} summary",
        "book summary",
        "audiobook summary",
        "self improvement",
        "personal development",
        "youtube book summary",
    ]


def _default_hashtags(book_title: str) -> list[str]:
    compact = re.sub(r"[^A-Za-z0-9]", "", book_title) or "BookSummary"
    return [compact, "BookSummary", "SelfImprovement"]


def _fit_tag_budget(tags: list[str]) -> list[str]:
    fitted: list[str] = []
    used = 0
    for tag in tags:
        # YouTube counts commas between tags roughly as separators in the API list.
        cost = len(tag) + (1 if fitted else 0)
        if used + cost > _YOUTUBE_TAG_MAX:
            break
        fitted.append(tag)
        used += cost
    return fitted


def _loads_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if not text:
        raise LlmError("LLM returned an empty SEO response")

    fence = _JSON_FENCE.search(text)
    if fence:
        text = fence.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise LlmError("LLM SEO response was not valid JSON") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LlmError("LLM SEO response was not valid JSON") from exc

    if not isinstance(data, dict):
        raise LlmError("LLM SEO JSON must be an object")
    return data
