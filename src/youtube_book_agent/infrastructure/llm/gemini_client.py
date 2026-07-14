"""Google Gemini HTTP client (free-tier fallback)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from youtube_book_agent.infrastructure.llm.client import LlmError, LlmUnavailableError

logger = logging.getLogger(__name__)

_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiClient:
    """Generate text via the Gemini generateContent REST API."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 180.0,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 3,
    ) -> None:
        self._api_key = api_key.strip()
        self._model = model
        self._timeout = timeout_seconds
        self._transport = transport
        self._max_retries = max(1, max_retries)

    @property
    def provider_name(self) -> str:
        return f"gemini:{self._model}"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        if not self._api_key:
            raise LlmUnavailableError("GEMINI_API_KEY is not configured")
        if not prompt.strip():
            raise LlmError("Prompt must not be empty")

        user_text = prompt if not system else f"{system.strip()}\n\n{prompt.strip()}"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        }
        url = f"{_GEMINI_BASE}/models/{self._model}:generateContent"

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.post(url, params={"key": self._api_key}, json=payload)
            except httpx.TransportError as exc:
                last_error = LlmUnavailableError("Gemini API unreachable")
                last_error.__cause__ = exc
                if attempt < self._max_retries:
                    time.sleep(1.5 * attempt)
                    continue
                raise last_error from exc

            if response.status_code in {401, 403}:
                raise LlmUnavailableError(
                    f"Gemini authentication failed ({response.status_code})"
                )
            if response.status_code == 429 or response.status_code >= 500:
                last_error = LlmUnavailableError(
                    f"Gemini temporarily unavailable ({response.status_code})"
                )
                if attempt < self._max_retries:
                    logger.warning(
                        "Gemini %s on attempt %s/%s; retrying",
                        response.status_code,
                        attempt,
                        self._max_retries,
                    )
                    time.sleep(2.0 * attempt)
                    continue
                raise last_error
            if response.status_code >= 400:
                raise LlmError(
                    f"Gemini request failed ({response.status_code}): {response.text[:300]}"
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise LlmError("Gemini returned invalid JSON") from exc

            text = _extract_text(data)
            if not text:
                raise LlmError("Gemini returned an empty response")

            logger.info(
                "Gemini generation succeeded",
                extra={"stage": "resolve_source", "job_id": "-"},
            )
            return text

        assert last_error is not None
        raise last_error


def _extract_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    chunks: list[str] = []
    for part in parts:
        text = part.get("text")
        if isinstance(text, str) and text.strip():
            chunks.append(text.strip())
    return "\n".join(chunks).strip()
