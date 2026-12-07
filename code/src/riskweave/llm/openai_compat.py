"""OpenAI-compatible REST client over httpx (PLAN.md §16.2)."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import httpx

from riskweave.llm.base import LLMResult


class OpenAICompatClient:
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com",
    ) -> None:
        self.api_key = api_key
        self.model = model or "gpt-4o-mini"
        self.base_url = (base_url or "https://api.openai.com").rstrip("/")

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
        headers = {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = httpx.post(f"{self.base_url}/v1/chat/completions", headers=headers, json=payload, timeout=timeout_s)
            resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"]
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
