"""LLM provider catalog for settings + web UI."""

from __future__ import annotations

from dataclasses import dataclass

from youtube_book_agent.infrastructure.config import Settings


@dataclass(frozen=True, slots=True)
class LlmModelChoice:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class LlmProviderChoice:
    id: str
    label: str
    configured: bool
    models: tuple[LlmModelChoice, ...]
    default_model: str
    hint: str = ""


# Keep Gemini list here (was previously in voices.py).
GEMINI_MODELS: tuple[LlmModelChoice, ...] = (
    LlmModelChoice("gemini-2.5-flash-lite", "2.5 Flash Lite (best free quota)"),
    LlmModelChoice("gemini-2.5-flash", "2.5 Flash"),
    LlmModelChoice("gemini-2.0-flash", "2.0 Flash"),
    LlmModelChoice("gemini-2.0-flash-lite", "2.0 Flash Lite"),
)

GROQ_MODELS: tuple[LlmModelChoice, ...] = (
    LlmModelChoice("llama-3.3-70b-versatile", "Llama 3.3 70B (strong)"),
    LlmModelChoice("llama-3.1-8b-instant", "Llama 3.1 8B (fast)"),
    LlmModelChoice("gemma2-9b-it", "Gemma 2 9B"),
    LlmModelChoice("mixtral-8x7b-32768", "Mixtral 8x7B"),
)

OPENROUTER_MODELS: tuple[LlmModelChoice, ...] = (
    LlmModelChoice("meta-llama/llama-3.3-70b-instruct:free", "Llama 3.3 70B (free)"),
    LlmModelChoice("google/gemma-2-9b-it:free", "Gemma 2 9B (free)"),
    LlmModelChoice("mistralai/mistral-7b-instruct:free", "Mistral 7B (free)"),
    LlmModelChoice("qwen/qwen-2.5-7b-instruct:free", "Qwen 2.5 7B (free)"),
)

XAI_MODELS: tuple[LlmModelChoice, ...] = (
    LlmModelChoice("grok-3-mini", "Grok 3 Mini"),
    LlmModelChoice("grok-2-latest", "Grok 2"),
)

# Back-compat alias used by older imports.
GEMINI_MODEL_CHOICES: tuple[tuple[str, str], ...] = tuple(
    (m.id, m.label) for m in GEMINI_MODELS
)


def list_llm_providers(settings: Settings) -> list[LlmProviderChoice]:
    """Providers shown in the web UI, with key-configured flags."""
    return [
        LlmProviderChoice(
            id="auto",
            label="Auto (Ollama → free cloud keys)",
            configured=True,
            models=(),
            default_model="",
            hint="Tries Ollama, then any configured free APIs in order.",
        ),
        LlmProviderChoice(
            id="gemini",
            label="Google Gemini",
            configured=bool(settings.gemini_api_key.strip()),
            models=GEMINI_MODELS,
            default_model=settings.gemini_model or GEMINI_MODELS[0].id,
            hint="Set GEMINI_API_KEY in .env",
        ),
        LlmProviderChoice(
            id="groq",
            label="Groq (free tier — recommended)",
            configured=bool(settings.groq_api_key.strip()),
            models=GROQ_MODELS,
            default_model=settings.groq_model or GROQ_MODELS[0].id,
            hint="Get a free key at console.groq.com — set GROQ_API_KEY",
        ),
        LlmProviderChoice(
            id="openrouter",
            label="OpenRouter (free models)",
            configured=bool(settings.openrouter_api_key.strip()),
            models=OPENROUTER_MODELS,
            default_model=settings.openrouter_model or OPENROUTER_MODELS[0].id,
            hint="Get a key at openrouter.ai — set OPENROUTER_API_KEY",
        ),
        LlmProviderChoice(
            id="xai",
            label="xAI Grok",
            configured=bool(settings.xai_api_key.strip()),
            models=XAI_MODELS,
            default_model=settings.xai_model or XAI_MODELS[0].id,
            hint="Get a key at console.x.ai — set XAI_API_KEY",
        ),
        LlmProviderChoice(
            id="ollama",
            label="Ollama only (local)",
            configured=True,
            models=(LlmModelChoice(settings.ollama_model, settings.ollama_model),),
            default_model=settings.ollama_model,
            hint="Requires ollama serve running locally",
        ),
    ]
