"""OpenAI-compatible chat client (Groq, OpenRouter, xAI Grok, etc.)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from youtube_book_agent.infrastructure.llm.client import LlmError, LlmUnavailableError

logger = logging.getLogger(__name__)


class OpenAiCompatibleClient:
    """Generate text via an OpenAI-style ``/chat/completions`` endpoint."""

    def __init__(
        self,
        *,
        provider_id: str,
        api_key: str,
        model: str,
        base_url: str,
        timeout_seconds: float = 180.0,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 3,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self._provider_id = provider_id
        self._api_key = api_key.strip()
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport
        self._max_retries = max(1, max_retries)
        self._extra_headers = extra_headers or {}

    @property
    def provider_name(self) -> str:
        return f"{self._provider_id}:{self._model}"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        if not self._api_key:
            raise LlmUnavailableError(f"{self._provider_id} API key is not configured")
        if not prompt.strip():
            raise LlmError("Prompt must not be empty")

        messages: list[dict[str, str]] = []
        if system and system.strip():
            messages.append({"role": "system", "content": system.strip()})
        messages.append({"role": "user", "content": prompt.strip()})

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.7,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        url = f"{self._base_url}/chat/completions"

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.post(url, headers=headers, json=payload)
            except httpx.TransportError as exc:
                last_error = LlmUnavailableError(f"{self._provider_id} API unreachable")
                last_error.__cause__ = exc
                if attempt < self._max_retries:
                    time.sleep(1.5 * attempt)
                    continue
                raise last_error from exc

            if response.status_code in {401, 403}:
                raise LlmUnavailableError(
                    f"{self._provider_id} authentication failed ({response.status_code}). "
                    "Check the API key in .env"
                )
            if response.status_code == 429 or response.status_code >= 500:
                last_error = LlmUnavailableError(
                    f"{self._provider_id} temporarily unavailable ({response.status_code})"
                )
                if attempt < self._max_retries:
                    logger.warning(
                        "%s %s on attempt %s/%s; retrying",
                        self._provider_id,
                        response.status_code,
                        attempt,
                        self._max_retries,
                    )
                    time.sleep(2.0 * attempt)
                    continue
                raise last_error
            if response.status_code >= 400:
                raise LlmError(
                    f"{self._provider_id} request failed ({response.status_code}): "
                    f"{response.text[:300]}"
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise LlmError(f"{self._provider_id} returned invalid JSON") from exc

            text = _extract_text(data)
            if not text:
                raise LlmError(f"{self._provider_id} returned an empty response")
            return text

        assert last_error is not None
        raise last_error


def _extract_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p.strip() for p in parts if p.strip()).strip()
    return ""
