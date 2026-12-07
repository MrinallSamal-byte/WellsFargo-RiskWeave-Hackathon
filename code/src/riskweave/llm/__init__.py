"""LLM client factory returning FakeLLM when provider=='none' or send disabled (AGENTS.md §5)."""

from __future__ import annotations

from riskweave.llm.anthropic import AnthropicClient
from riskweave.llm.base import LLMClient, LLMResult
from riskweave.llm.fake import FakeLLM
from riskweave.llm.ollama import OllamaClient
from riskweave.llm.openai_compat import OpenAICompatClient
from riskweave.settings import Settings


def get_client(settings: Settings) -> LLMClient:
    """Return configured LLMClient; defaults to FakeLLM when LLM_PROVIDER=none or send disallowed."""
    provider = settings.LLM_PROVIDER.lower().strip()
    if provider == "none" or not settings.LLM_SEND_ALLOWED:
        return FakeLLM()
    if provider == "ollama":
        return OllamaClient(base_url=settings.LLM_BASE_URL or "http://localhost:11434", model=settings.LLM_MODEL or "qwen3:8b")
    if provider == "anthropic" and settings.LLM_API_KEY:
        return AnthropicClient(api_key=settings.LLM_API_KEY, model=settings.LLM_MODEL or "claude-3-5-haiku-latest", base_url=settings.LLM_BASE_URL or "https://api.anthropic.com")
    if provider == "openai" and settings.LLM_API_KEY:
        return OpenAICompatClient(api_key=settings.LLM_API_KEY, model=settings.LLM_MODEL or "gpt-4o-mini", base_url=settings.LLM_BASE_URL or "https://api.openai.com")
    return FakeLLM()


__all__ = [
    "AnthropicClient",
    "FakeLLM",
    "LLMClient",
    "LLMResult",
    "OllamaClient",
    "OpenAICompatClient",
    "get_client",
]
