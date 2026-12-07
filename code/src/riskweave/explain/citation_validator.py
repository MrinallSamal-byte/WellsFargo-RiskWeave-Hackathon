"""Strict citation, numeric grounding, and safety validator for LLM outputs (PLAN.md §16.4)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from riskweave.models.common import ReviewStatus
from riskweave.models.insight import Insight

_CITE_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_-])\d+(?:[.,]\d+)?%?")
_DATE_RE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_ID_TOKEN_RE = re.compile(r"\b[A-Z]{2,4}-[A-Z0-9-]{2,}\b")

_FORBIDDEN_AUTONOMOUS_PHRASES = (
    "we have blocked",
    "automatically blocked",
    "auto-blocked",
    "auto-escalated",
    "automatically escalated",
    "system confirmed",
    "confirmed fraud",
    "blocked all transfers",
)


@dataclass
class ValidationResult:
    valid: bool
    reasons: list[str] = field(default_factory=list)


def _extract_numbers_from_json(obj: Any, out_floats: set[float], out_strs: set[str]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out_floats.add(round(float(obj), 4))
        out_floats.add(round(float(obj) * 100.0, 2))  # allow percentage representation
        out_strs.add(str(obj))
        return
    if isinstance(obj, str):
        for m in _NUM_RE.findall(obj):
            clean = m.rstrip("%").replace(",", "")
            out_strs.add(clean)
            try:
                out_floats.add(round(float(clean), 4))
            except ValueError:
                pass
        for d in _DATE_RE.findall(obj):
            out_strs.add(d)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _extract_numbers_from_json(v, out_floats, out_strs)
    elif isinstance(obj, list):
        for v in obj:
            _extract_numbers_from_json(v, out_floats, out_strs)


def validate(data: Any, insight: Insight) -> ValidationResult:
    """Validate structured LLM output against Insight JSON (PLAN.md §16.4)."""
    reasons: list[str] = []

    if not isinstance(data, dict):
        return ValidationResult(valid=False, reasons=["Output is not a JSON object"])

    summary = data.get("summary")
    key_points = data.get("key_points", [])
    uncertainties = data.get("uncertainties", [])
    if not isinstance(summary, str) or not summary.strip():
        reasons.append("Missing or empty 'summary' string")
        return ValidationResult(valid=False, reasons=reasons)
    if not isinstance(key_points, list) or not all(isinstance(k, str) for k in key_points):
        reasons.append("'key_points' must be a list of strings")
    if not isinstance(uncertainties, list) or not all(isinstance(u, str) for u in uncertainties):
        reasons.append("'uncertainties' must be a list of strings")

    # Length checks
    words = summary.split()
    if len(words) > 120 or len(summary) > 1500:
        reasons.append(f"Summary exceeds length limit ({len(words)} words)")
    if isinstance(key_points, list) and len(key_points) > 5:
        reasons.append("Too many key_points (> 5)")

    # Valid evidence / counter-evidence IDs in insight
    valid_ids = {ev.signal_id for ev in insight.evidence}
    valid_ids.update(c.signal_id for c in insight.counter_evidence if c.signal_id)

    # Check sentences & citations
    all_texts = [summary] + ([k for k in key_points] if isinstance(key_points, list) else [])
    for text in all_texts:
        for sent in _SENTENCE_SPLIT_RE.split(text.strip()):
            sent = sent.strip()
            if not sent:
                continue
            cites = _CITE_RE.findall(sent)
            if not cites:
                reasons.append(f"Sentence missing citation: {sent[:80]}")
            for cid in cites:
                if cid not in valid_ids:
                    reasons.append(f"Cited unknown evidence ID [{cid}]")

    # Numeric & date grounding
    insight_dict = insight.model_dump(mode="json", by_alias=True)
    allowed_floats: set[float] = set()
    allowed_strs: set[str] = set()
    _extract_numbers_from_json(insight_dict, allowed_floats, allowed_strs)
    # Also allow count of evidence items and source types
    allowed_floats.add(float(len(insight.evidence)))
    allowed_floats.add(float(len({ev.source_type for ev in insight.evidence})))

    combined_text = " ".join(all_texts + (uncertainties if isinstance(uncertainties, list) else []))
    # Strip citations before checking numbers so ID hex digits don't confuse
    stripped_text = _CITE_RE.sub(" ", combined_text)

    for d_tok in _DATE_RE.findall(stripped_text):
        if d_tok not in allowed_strs:
            reasons.append(f"Invented date '{d_tok}' not in insight")

    for num_tok in _NUM_RE.findall(stripped_text):
        clean = num_tok.rstrip("%").replace(",", "")
        if clean in allowed_strs:
            continue
        try:
            fval = float(clean)
        except ValueError:
            continue
        if not any(abs(fval - af) <= max(0.015, 0.02 * abs(af)) for af in allowed_floats):
            reasons.append(f"Invented number '{num_tok}' not in insight")

    # Entity/record token check: any uppercase CODE-TOKEN appearing in output must exist in serialized insight
    insight_blob = json.dumps(insight_dict, default=str)
    for tok in _ID_TOKEN_RE.findall(stripped_text):
        if tok not in insight_blob:
            reasons.append(f"Unknown entity or record token '{tok}' not in insight")

    # Forbidden autonomous-decision phrasing
    low = combined_text.lower()
    for phrase in _FORBIDDEN_AUTONOMOUS_PHRASES:
        if phrase in low:
            if phrase == "confirmed fraud" and insight.review_status == ReviewStatus.CONFIRMED:
                continue
            reasons.append(f"Forbidden autonomous phrase '{phrase}'")

    return ValidationResult(valid=(len(reasons) == 0), reasons=reasons)
