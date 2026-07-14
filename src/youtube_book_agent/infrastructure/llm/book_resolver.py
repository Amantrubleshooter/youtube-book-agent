"""Resolve a book title into a chapter-wise source brief via LLM."""

from __future__ import annotations

import logging

from youtube_book_agent.domain.value_objects import BookInput, SourceDocument
from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError
from youtube_book_agent.infrastructure.tts.voices import word_targets_for_minutes

logger = logging.getLogger(__name__)

_SYSTEM_EN = (
    "You are a careful literary research assistant for YouTube audiobook channels. "
    "Produce original chapter-by-chapter educational briefs. "
    "Do not copy copyrighted book text verbatim. "
    "If unsure of a detail, stick to widely known plot/ideas and say so briefly."
)

_SYSTEM_HI = (
    "आप YouTube ऑडियोबुक चैनलों के लिए सावधान शोध सहायक हैं। "
    "मूल अध्याय-दर-अध्याय शैक्षिक संक्षेप लिखें। "
    "कॉपीराइट वाली किताब का पाठ शब्दशः न लिखें। अनिश्चित विवरण न गढ़ें।"
)

_USER_PROMPT_TEMPLATE = """\
Create a CHAPTER-WISE source brief for a YouTube audiobook-style video about "{title}".

Language: {language_instruction}

Goal: A listener should understand the book as it is organized in the real book —
chapter by chapter — like popular YouTube audiobook / book-summary channels
(full walkthrough, not a short tip-list).

Write original content with this structure:

1) Book overview (short): author, setting/context, main conflict or thesis
2) Chapter guide: use the REAL chapter structure of the book when known.
   - Aim for every major chapter (typically 8–20 chapters depending on the book).
   - For EACH chapter include:
     - Chapter number and title (real title if known)
     - What happens / what is taught in that chapter (detailed, spoken-friendly notes)
     - Key characters, turning points, or practical lessons in that chapter
     - Why this chapter matters to the whole book
3) Ending notes: how the book resolves / final takeaway

Requirements:
- Organize clearly with headings like "Chapter 1: …"
- Be specific and story/idea rich — this feeds a long spoken narration
- Aim for roughly {min_words}–{max_words} words total
- Depth must support a {min_minutes}–{max_minutes} minute spoken audiobook summary
- Do NOT write the final YouTube hook/CTA script yet
- Do NOT invent fake quotes or page numbers
- Do NOT collapse the book into only 3–5 vague "lessons" — stay chapter-wise
"""


class LlmBookResolver:
    """BookResolver adapter: title → chapter-wise LLM brief as ``SourceDocument``."""

    def __init__(self, llm: LlmClient) -> None:
        self._llm = llm

    def resolve(
        self,
        book_input: BookInput,
        *,
        language: str = "english",
        target_minutes: int = 6,
    ) -> SourceDocument:
        if book_input.input_type != "title":
            raise ValueError(
                "LlmBookResolver only supports title input; use PdfExtractor for PDFs"
            )
        title = (book_input.title or "").strip()
        if not title:
            raise ValueError("Book title must not be empty")
        if language not in {"english", "hindi"}:
            raise ValueError(f"Unsupported language: {language}")

        min_words, max_words = word_targets_for_minutes(target_minutes, language=language)
        # Brief should be rich enough to drive a full chapter walkthrough script.
        brief_min = max(700, int(min_words * 0.65))
        brief_max = max(brief_min + 400, int(max_words * 0.85))
        max_minutes = target_minutes + 2

        if language == "hindi":
            language_instruction = "Write the entire brief in Hindi (Devanagari)."
            system = _SYSTEM_HI
        else:
            language_instruction = "Write the entire brief in clear English."
            system = _SYSTEM_EN

        prompt = _USER_PROMPT_TEMPLATE.format(
            title=title,
            language_instruction=language_instruction,
            min_words=brief_min,
            max_words=brief_max,
            min_minutes=target_minutes,
            max_minutes=max_minutes,
        )
        try:
            text = self._llm.generate(prompt, system=system)
        except LlmError:
            logger.exception(
                "Failed to resolve book title via %s",
                self._llm.provider_name,
                extra={"stage": "resolve_source", "job_id": "-"},
            )
            raise

        if not text.strip():
            raise LlmError(f"LLM returned empty brief for title {title!r}")

        logger.info(
            "Resolved title %r via %s (%s chars)",
            title,
            self._llm.provider_name,
            len(text),
            extra={"stage": "resolve_source", "job_id": "-"},
        )
        return SourceDocument(
            title=title,
            text=text.strip(),
            origin="llm_summary",
            page_count=None,
        )
