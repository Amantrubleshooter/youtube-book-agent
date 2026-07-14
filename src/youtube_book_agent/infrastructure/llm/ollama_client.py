"""Ollama HTTP client (local, preferred)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from youtube_book_agent.infrastructure.llm.client import LlmError, LlmUnavailableError

logger = logging.getLogger(__name__)


class OllamaClient:
    """Generate text via the local Ollama HTTP API."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return f"ollama:{self._model}"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        if not prompt.strip():
            raise LlmError("Prompt must not be empty")

        payload: dict[str, Any] = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
        }
        if system:
            payload["system"] = system

        url = f"{self._base_url}/api/generate"
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                response = client.post(url, json=payload)
        except httpx.TransportError as exc:
            raise LlmUnavailableError(f"Ollama unreachable at {self._base_url}") from exc

        if response.status_code >= 500:
            raise LlmUnavailableError(
                f"Ollama server error {response.status_code} at {self._base_url}"
            )
        if response.status_code >= 400:
            raise LlmError(f"Ollama request failed ({response.status_code}): {response.text[:300]}")

        try:
            data = response.json()
        except ValueError as exc:
            raise LlmError("Ollama returned invalid JSON") from exc

        text = data.get("response")
        if not isinstance(text, str) or not text.strip():
            raise LlmError("Ollama returned an empty response")

        logger.info("Ollama generation succeeded", extra={"stage": "resolve_source", "job_id": "-"})
        return text.strip()
