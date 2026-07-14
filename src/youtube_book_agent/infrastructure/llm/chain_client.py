"""Try a list of LLM clients until one succeeds."""

from __future__ import annotations

import logging

from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError, LlmUnavailableError

logger = logging.getLogger(__name__)


class ChainLlmClient:
    """Try each client in order; skip ones that raise ``LlmUnavailableError``."""

    def __init__(self, clients: list[LlmClient]) -> None:
        if not clients:
            raise ValueError("ChainLlmClient requires at least one client")
        self._clients = clients

    @property
    def provider_name(self) -> str:
        names = "|".join(c.provider_name for c in self._clients)
        return f"chain({names})"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        errors: list[str] = []
        last_exc: Exception | None = None
        for client in self._clients:
            try:
                return client.generate(prompt, system=system)
            except LlmUnavailableError as exc:
                logger.warning(
                    "LLM unavailable (%s): %s",
                    client.provider_name,
                    exc,
                )
                errors.append(f"{client.provider_name}: {exc}")
                last_exc = exc
                continue
            except LlmError as exc:
                # Non-availability errors (bad JSON etc.) should not silently skip
                # unless we want resilience — treat as hard fail for that provider
                # and continue the chain so quota/format blips can fall through.
                logger.warning(
                    "LLM error (%s); trying next: %s",
                    client.provider_name,
                    exc,
                )
                errors.append(f"{client.provider_name}: {exc}")
                last_exc = exc
                continue

        detail = "; ".join(errors) if errors else "no providers"
        raise LlmUnavailableError(f"All LLM providers failed ({detail})") from last_exc
