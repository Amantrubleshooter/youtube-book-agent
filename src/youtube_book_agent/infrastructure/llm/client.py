"""Shared LLM client contracts and errors."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class LlmError(Exception):
    """Base error for LLM operations."""


class LlmUnavailableError(LlmError):
    """Raised when a provider cannot be reached or is not configured."""


@runtime_checkable
class LlmClient(Protocol):
    """Minimal text-generation port used by resolvers and script generators."""

    @property
    def provider_name(self) -> str:
        """Human-readable provider id for logs."""

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        """Return model text for ``prompt``. Raises ``LlmError`` on failure."""
