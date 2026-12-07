"""Anthropic Messages REST client over httpx (PLAN.md §16.2)."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import httpx

from riskweave.llm.base import LLMResult


class AnthropicClient:
    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "claude-3-5-haiku-latest",
        base_url: str = "https://api.anthropic.com",
    ) -> None:
        self.api_key = api_key
        self.model = model or "claude-3-5-haiku-latest"
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")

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
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        try:
            resp = httpx.post(f"{self.base_url}/v1/messages", headers=headers, json=payload, timeout=timeout_s)
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            raw = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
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
