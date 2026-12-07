"""Local Ollama REST LLM client (PLAN.md §16.2)."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import httpx

from riskweave.llm.base import LLMResult


class OllamaClient:
    name = "ollama"

    def __init__(self, *, base_url: str = "http://localhost:11434", model: str = "qwen3:8b") -> None:
        self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        self.model = model or "qwen3:8b"

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        max_tokens: int = 800,
        timeout_s: float = 20.0,
    ) -> LLMResult:
        prompt_hash = hashlib.sha256(f"{system}\n{user}".encode("utf-8")).hexdigest()
        t0 = time.perf_counter()
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": max_tokens},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=timeout_s)
            resp.raise_for_status()
            raw = resp.json().get("message", {}).get("content", "")
            data = json.loads(raw)
            return LLMResult(
                ok=True,
                data=data,
                raw_text=raw,
                model=self.model,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=None,
                prompt_hash=prompt_hash,
            )
        except Exception as exc:  # noqa: BLE001
            return LLMResult(
                ok=False,
                data=None,
                raw_text="",
                model=self.model,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=str(exc),
                prompt_hash=prompt_hash,
            )
