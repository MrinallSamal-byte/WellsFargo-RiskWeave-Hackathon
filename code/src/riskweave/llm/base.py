"""LLM client protocol and response dataclass (PLAN.md §16.2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class LLMResult:
    ok: bool
    data: dict[str, Any] | None
    raw_text: str
    model: str
    latency_ms: int
    error: str | None
    prompt_hash: str


class LLMClient(Protocol):
    name: str
    model: str

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        max_tokens: int = 800,
        timeout_s: float = 20.0,
    ) -> LLMResult: ...
