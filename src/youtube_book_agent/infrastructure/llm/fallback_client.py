"""Try primary LLM, then fallback (Ollama → Gemini)."""

from __future__ import annotations

import logging

from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError, LlmUnavailableError

logger = logging.getLogger(__name__)


class FallbackLlmClient:
    """Use ``primary`` until it is unavailable, then ``fallback``."""

    def __init__(self, primary: LlmClient, fallback: LlmClient) -> None:
        self._primary = primary
        self._fallback = fallback

    @property
    def provider_name(self) -> str:
        return f"fallback({self._primary.provider_name}|{self._fallback.provider_name})"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        try:
            return self._primary.generate(prompt, system=system)
        except LlmUnavailableError as primary_exc:
            logger.warning(
                "Primary LLM unavailable (%s); trying fallback (%s): %s",
                self._primary.provider_name,
                self._fallback.provider_name,
                primary_exc,
            )
            try:
                return self._fallback.generate(prompt, system=system)
            except LlmError as fallback_exc:
                raise LlmUnavailableError(
                    f"Primary ({self._primary.provider_name}) and fallback "
                    f"({self._fallback.provider_name}) both failed"
                ) from fallback_exc
