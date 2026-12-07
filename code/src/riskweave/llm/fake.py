"""Deterministic offline FakeLLM client for tests and provider=none (PLAN.md §16.2)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from riskweave.llm.base import LLMResult


class FakeLLM:
    """Deterministic fake LLM generating strictly grounded JSON from prompt payload."""

    name = "fake"

    def __init__(
        self,
        *,
        model: str = "fake-deterministic-v1",
        canned_data: dict[str, Any] | None = None,
        fail: bool = False,
        raw_override: str | None = None,
    ) -> None:
        self.model = model
        self.canned_data = canned_data
        self.fail = fail
        self.raw_override = raw_override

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
        if self.fail:
            return LLMResult(
                ok=False,
                data=None,
                raw_text="",
                model=self.model,
                latency_ms=1,
                error="Simulated provider failure",
                prompt_hash=prompt_hash,
            )
        if self.raw_override is not None:
            try:
                parsed = json.loads(self.raw_override)
                return LLMResult(
                    ok=True,
                    data=parsed,
                    raw_text=self.raw_override,
                    model=self.model,
                    latency_ms=1,
                    error=None,
                    prompt_hash=prompt_hash,
                )
            except Exception as exc:  # noqa: BLE001
                return LLMResult(
                    ok=False,
                    data=None,
                    raw_text=self.raw_override,
                    model=self.model,
                    latency_ms=1,
                    error=f"Invalid JSON: {exc}",
                    prompt_hash=prompt_hash,
                )
        if self.canned_data is not None:
            return LLMResult(
                ok=True,
                data=self.canned_data,
                raw_text=json.dumps(self.canned_data, sort_keys=True),
                model=self.model,
                latency_ms=1,
                error=None,
                prompt_hash=prompt_hash,
            )

        # Grounded echo summary using only IDs present in user prompt
        sig_ids = re.findall(r"SIG-[a-z0-9-]+", user)
        cite = f"[{sig_ids[0]}]" if sig_ids else ""
        is_ni = '"NEEDS_INVESTIGATION"' in user
        prefix = "Evidence is inconclusive and requires human review" if is_ni else "Risk signals accumulated across multiple sources"
        data = {
            "summary": f"{prefix} {cite}.".strip(),
            "key_points": [f"Supporting evidence observed {cite}.".strip()] if cite else [],
            "uncertainties": [],
        }
        return LLMResult(
            ok=True,
            data=data,
            raw_text=json.dumps(data, sort_keys=True),
            model=self.model,
            latency_ms=1,
            error=None,
            prompt_hash=prompt_hash,
        )
