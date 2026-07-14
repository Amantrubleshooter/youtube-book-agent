"""Unit tests for Ollama / Gemini / fallback LLM clients."""

from __future__ import annotations

import json

import httpx
import pytest

from youtube_book_agent.infrastructure.llm import (
    FallbackLlmClient,
    GeminiClient,
    LlmError,
    LlmUnavailableError,
    OllamaClient,
)


def _ollama_handler(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/api/generate"
    body = json.loads(request.content.decode())
    assert body["model"] == "llama3.2"
    assert body["stream"] is False
    return httpx.Response(200, json={"response": "Ollama brief about the book."})


def test_ollama_generate_success() -> None:
    client = OllamaClient(
        base_url="http://ollama.test",
        model="llama3.2",
        transport=httpx.MockTransport(_ollama_handler),
    )
    text = client.generate("Summarize Atomic Habits", system="Be concise")
    assert "Ollama brief" in text
    assert client.provider_name == "ollama:llama3.2"


def test_ollama_unavailable_on_transport_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = OllamaClient(
        base_url="http://ollama.test",
        model="llama3.2",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmUnavailableError, match="unreachable"):
        client.generate("hello")


def test_ollama_empty_prompt_raises() -> None:
    client = OllamaClient(base_url="http://ollama.test", model="llama3.2")
    with pytest.raises(LlmError, match="empty"):
        client.generate("   ")


def _gemini_handler(request: httpx.Request) -> httpx.Response:
    assert "generateContent" in request.url.path
    assert request.url.params.get("key") == "test-key"
    return httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"parts": [{"text": "Gemini brief about the book."}]}}
            ]
        },
    )


def test_gemini_generate_success() -> None:
    client = GeminiClient(
        api_key="test-key",
        model="gemini-2.0-flash",
        transport=httpx.MockTransport(_gemini_handler),
    )
    text = client.generate("Summarize Deep Work")
    assert "Gemini brief" in text


def test_gemini_missing_key_unavailable() -> None:
    client = GeminiClient(api_key="", model="gemini-2.0-flash")
    with pytest.raises(LlmUnavailableError, match="GEMINI_API_KEY"):
        client.generate("hello")


def test_fallback_uses_primary_when_available() -> None:
    primary = OllamaClient(
        base_url="http://ollama.test",
        model="llama3.2",
        transport=httpx.MockTransport(_ollama_handler),
    )

    def gemini_should_not_run(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("fallback should not be called")

    fallback = GeminiClient(
        api_key="test-key",
        model="gemini-2.0-flash",
        transport=httpx.MockTransport(gemini_should_not_run),
    )
    client = FallbackLlmClient(primary, fallback)
    assert "Ollama brief" in client.generate("title")


def test_fallback_switches_when_primary_unavailable() -> None:
    def ollama_down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    primary = OllamaClient(
        base_url="http://ollama.test",
        model="llama3.2",
        transport=httpx.MockTransport(ollama_down),
    )
    fallback = GeminiClient(
        api_key="test-key",
        model="gemini-2.0-flash",
        transport=httpx.MockTransport(_gemini_handler),
    )
    client = FallbackLlmClient(primary, fallback)
    assert "Gemini brief" in client.generate("title")
