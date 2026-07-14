"""LLM client adapters (Ollama, Gemini, fallback)."""

from youtube_book_agent.infrastructure.llm.book_resolver import LlmBookResolver
from youtube_book_agent.infrastructure.llm.client import LlmClient, LlmError, LlmUnavailableError
from youtube_book_agent.infrastructure.llm.factory import build_llm_client
from youtube_book_agent.infrastructure.llm.fallback_client import FallbackLlmClient
from youtube_book_agent.infrastructure.llm.gemini_client import GeminiClient
from youtube_book_agent.infrastructure.llm.ollama_client import OllamaClient
from youtube_book_agent.infrastructure.llm.openai_compatible_client import OpenAiCompatibleClient
from youtube_book_agent.infrastructure.llm.script_generator import LlmScriptGenerator
from youtube_book_agent.infrastructure.llm.seo_generator import LlmSeoGenerator

__all__ = [
    "FallbackLlmClient",
    "GeminiClient",
    "LlmBookResolver",
    "LlmClient",
    "LlmError",
    "LlmScriptGenerator",
    "LlmSeoGenerator",
    "LlmUnavailableError",
    "OllamaClient",
    "OpenAiCompatibleClient",
    "build_llm_client",
]
