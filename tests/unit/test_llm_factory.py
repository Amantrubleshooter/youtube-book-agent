"""Unit tests for LLM factory wiring."""

from __future__ import annotations

from youtube_book_agent.infrastructure.config import Settings
from youtube_book_agent.infrastructure.llm import build_llm_client
from youtube_book_agent.infrastructure.llm.chain_client import ChainLlmClient
from youtube_book_agent.infrastructure.llm.fallback_client import FallbackLlmClient
from youtube_book_agent.infrastructure.llm.openai_compatible_client import OpenAiCompatibleClient


def test_build_llm_client_returns_auto_chain() -> None:
    settings = Settings(
        _env_file=None,
        ollama_base_url="http://127.0.0.1:11434",
        ollama_model="llama3.2",
        gemini_api_key="key",
        gemini_model="gemini-2.0-flash",
    )
    client = build_llm_client(settings)
    assert isinstance(client, (FallbackLlmClient, ChainLlmClient))
    assert "ollama" in client.provider_name
    assert "gemini" in client.provider_name


def test_build_groq_client() -> None:
    settings = Settings(
        _env_file=None,
        groq_api_key="gsk_test",
        groq_model="llama-3.3-70b-versatile",
    )
    client = build_llm_client(settings, provider="groq")
    assert isinstance(client, OpenAiCompatibleClient)
    assert client.provider_name.startswith("groq:")


def test_auto_includes_groq_when_configured() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_key="gkey",
        groq_api_key="gsk_test",
    )
    client = build_llm_client(settings, provider="auto")
    assert "groq" in client.provider_name
    assert "gemini" in client.provider_name
