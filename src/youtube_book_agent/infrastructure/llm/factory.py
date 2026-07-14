"""Factory helpers to wire LLM clients from Settings (composition-root friendly)."""

from __future__ import annotations

from youtube_book_agent.infrastructure.config import Settings
from youtube_book_agent.infrastructure.llm.chain_client import ChainLlmClient
from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmUnavailableError
from youtube_book_agent.infrastructure.llm.fallback_client import FallbackLlmClient
from youtube_book_agent.infrastructure.llm.gemini_client import GeminiClient
from youtube_book_agent.infrastructure.llm.ollama_client import OllamaClient
from youtube_book_agent.infrastructure.llm.openai_compatible_client import OpenAiCompatibleClient
from youtube_book_agent.infrastructure.llm.providers import (
    GEMINI_MODELS,
    GROQ_MODELS,
    OPENROUTER_MODELS,
    XAI_MODELS,
)


def build_llm_client(
    settings: Settings,
    *,
    provider: str | None = None,
    model: str | None = None,
    gemini_model: str | None = None,
) -> LlmClient:
    """Build an LLM client for the requested provider (or auto chain)."""
    chosen = (provider or "auto").strip().lower() or "auto"

    # Legacy: gemini_model alone implies Gemini when provider is auto/gemini.
    if chosen in {"auto", "gemini"} and not model and gemini_model:
        model = gemini_model

    if chosen == "auto":
        return _build_auto_chain(settings, gemini_model=gemini_model or model)
    if chosen == "ollama":
        return OllamaClient(base_url=settings.ollama_base_url, model=model or settings.ollama_model)
    if chosen == "gemini":
        return _gemini(settings, model or settings.gemini_model)
    if chosen == "groq":
        return _groq(settings, model or settings.groq_model)
    if chosen == "openrouter":
        return _openrouter(settings, model or settings.openrouter_model)
    if chosen == "xai":
        return _xai(settings, model or settings.xai_model)

    raise LlmUnavailableError(f"Unknown LLM provider: {chosen}")


def _build_auto_chain(settings: Settings, *, gemini_model: str | None = None) -> LlmClient:
    clients: list[LlmClient] = [
        OllamaClient(base_url=settings.ollama_base_url, model=settings.ollama_model),
    ]
    if settings.groq_api_key.strip():
        clients.append(_groq(settings, settings.groq_model))
    if settings.gemini_api_key.strip():
        clients.append(_gemini(settings, gemini_model or settings.gemini_model))
    if settings.openrouter_api_key.strip():
        clients.append(_openrouter(settings, settings.openrouter_model))
    if settings.xai_api_key.strip():
        clients.append(_xai(settings, settings.xai_model))

    if len(clients) == 1:
        # Keep classic Ollama → Gemini shape even when Gemini key is empty
        # so errors stay familiar.
        return FallbackLlmClient(clients[0], _gemini(settings, gemini_model or settings.gemini_model))
    return ChainLlmClient(clients)


def _gemini(settings: Settings, model: str | None) -> GeminiClient:
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=(model or settings.gemini_model or GEMINI_MODELS[0].id).strip(),
    )


def _groq(settings: Settings, model: str | None) -> OpenAiCompatibleClient:
    return OpenAiCompatibleClient(
        provider_id="groq",
        api_key=settings.groq_api_key,
        model=(model or settings.groq_model or GROQ_MODELS[0].id).strip(),
        base_url="https://api.groq.com/openai/v1",
    )


def _openrouter(settings: Settings, model: str | None) -> OpenAiCompatibleClient:
    return OpenAiCompatibleClient(
        provider_id="openrouter",
        api_key=settings.openrouter_api_key,
        model=(model or settings.openrouter_model or OPENROUTER_MODELS[0].id).strip(),
        base_url="https://openrouter.ai/api/v1",
        extra_headers={
            "HTTP-Referer": "https://localhost",
            "X-Title": "YouTube Book Agent",
        },
    )


def _xai(settings: Settings, model: str | None) -> OpenAiCompatibleClient:
    return OpenAiCompatibleClient(
        provider_id="xai",
        api_key=settings.xai_api_key,
        model=(model or settings.xai_model or XAI_MODELS[0].id).strip(),
        base_url="https://api.x.ai/v1",
    )
