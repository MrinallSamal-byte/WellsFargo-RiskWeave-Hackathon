"""Prompt injection sanitization and untrusted record delimiter wrapping (PLAN.md §16.5)."""

from __future__ import annotations

import json
from typing import Any

MAX_RECORD_CHARS = 500
MAX_PROMPT_CHARS = 24000


def sanitize_record_text(text: str, *, max_chars: int = MAX_RECORD_CHARS) -> str:
    """Strip angle brackets that could break <record> delimiters and clamp length."""
    cleaned = text.replace("<", " ").replace(">", " ").strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3] + "..."
    return cleaned


def wrap_record(text: str) -> str:
    return f"<record>{sanitize_record_text(text)}</record>"


def build_safe_insight_prompt_payload(insight_dict: dict[str, Any]) -> str:
    """Create a compact, sanitized JSON string for LLM prompts within token budget."""
    compact = {
        "insight_id": insight_dict.get("insight_id"),
        "state": insight_dict.get("state"),
        "review_status": insight_dict.get("review_status"),
        "title": sanitize_record_text(str(insight_dict.get("title", "")), max_chars=200),
        "failure_mode": insight_dict.get("failure_mode"),
        "confidence": insight_dict.get("confidence"),
        "timing": insight_dict.get("timing"),
        "affected_entities": insight_dict.get("affected_entities", [])[:10],
        "temporal_patterns": [
            {
                "type": tp.get("type"),
                "text": sanitize_record_text(str(tp.get("text", "")), max_chars=240),
                "evidence": tp.get("evidence", []),
            }
            for tp in insight_dict.get("temporal_patterns", [])[:6]
        ],
        "evidence": [
            {
                "signal_id": ev.get("signal_id"),
                "source_type": ev.get("source_type"),
                "title": wrap_record(str(ev.get("title", ""))),
                "event_time": ev.get("event_time"),
                "weight": ev.get("weight"),
            }
            for ev in insight_dict.get("evidence", [])[:15]
        ],
        "counter_evidence": [
            {
                "signal_id": c.get("signal_id"),
                "reason": wrap_record(str(c.get("reason", ""))),
                "weight": c.get("weight"),
            }
            for c in insight_dict.get("counter_evidence", [])[:8]
        ],
        "uncertainty_reasons": [
            {"code": u.get("code"), "summary": sanitize_record_text(str(u.get("summary", "")), max_chars=200)}
            for u in insight_dict.get("uncertainty_reasons", [])[:6]
        ],
        "open_questions": [sanitize_record_text(str(q), max_chars=200) for q in insight_dict.get("open_questions", [])[:6]],
    }
    encoded = json.dumps(compact, sort_keys=True, default=str)
    if len(encoded) > MAX_PROMPT_CHARS:
        compact["evidence"] = compact["evidence"][:8]
        encoded = json.dumps(compact, sort_keys=True, default=str)[:MAX_PROMPT_CHARS]
    return encoded
