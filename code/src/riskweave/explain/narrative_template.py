"""Deterministic template narratives grounded in Insight JSON (PLAN.md §15.6)."""

from __future__ import annotations

import re

from riskweave.models.common import HypothesisState, InsightKind
from riskweave.models.insight import Insight, NarrativePayload

_REDACT_RE = re.compile(
    r"(ignore previous instructions|we have blocked|automatically blocked|auto-blocked|"
    r"auto-escalated|automatically escalated|system confirmed|confirmed fraud|blocked all transfers)",
    re.IGNORECASE,
)


def _safe_title(title: str) -> str:
    cleaned = _REDACT_RE.sub("[unverified text redacted]", title).replace("<", " ").replace(">", " ").strip()
    return cleaned[:140]


def render(insight: Insight) -> NarrativePayload:
    """Render deterministic narrative where every sentence cites existing evidence IDs."""
    ev_sorted = sorted(insight.evidence, key=lambda e: (-e.weight, e.signal_id))
    cites = [f"[{e.signal_id}]" for e in ev_sorted[:3]]
    cite_str = "".join(cites) if cites else (
        f"[{insight.counter_evidence[0].signal_id}]" if insight.counter_evidence and insight.counter_evidence[0].signal_id else ""
    )

    n_items = len(insight.evidence)
    n_types = len({e.source_type for e in insight.evidence})
    ent_names = ", ".join(e.id for e in insight.affected_entities[:3]) or "scoped entities"
    start_str = insight.timing.first_signal_at.strftime("%Y-%m-%d")
    asof_str = insight.timing.as_of.strftime("%Y-%m-%d")

    key_points: list[str] = []
    uncertainties = [u.summary for u in insight.uncertainty_reasons]

    if insight.state == HypothesisState.NEEDS_INVESTIGATION:
        s1 = (
            f"Evidence is inconclusive for {insight.failure_mode.name if insight.failure_mode else 'this pattern'} "
            f"across {ent_names} between {start_str} and {asof_str} {cite_str}."
        ).strip()
        s2 = (
            f"Optimistic score reaches {insight.confidence.p_opt:.2f} versus pessimistic {insight.confidence.p_pess:.2f} "
            f"across {n_items} signals ({n_types} source types) {cite_str}."
        ).strip()
        parts = [s1, s2]
        if insight.uncertainty_reasons and cite_str:
            u_summary = "; ".join(u.summary for u in insight.uncertainty_reasons[:2])
            parts.append(f"Key uncertainties requiring human investigation: {u_summary} {cite_str}.")
        text = " ".join(parts)
    elif insight.kind == InsightKind.NOVEL_PATTERN or insight.state == HypothesisState.NOVEL_CANDIDATE:
        kw = ", ".join(insight.novel_meta.keywords[:4]) if insight.novel_meta else "unmapped signals"
        s1 = (
            f"Unmapped pattern observed across {ent_names} from {start_str} to {asof_str} "
            f"with {n_items} correlated signals across {n_types} source types {cite_str}."
        ).strip()
        s2 = f"Distinctive cluster terms include {kw} (confidence {insight.confidence.p_mid:.2f}) {cite_str}.".strip()
        text = f"{s1} {s2}"
    elif insight.state == HypothesisState.WATCH:
        s1 = (
            f"Early weak signals ({n_items} items across {n_types} sources) are under watch for "
            f"{insight.failure_mode.name if insight.failure_mode else 'candidate risk'} on {ent_names} {cite_str}."
        ).strip()
        s2 = f"Current confidence is {insight.confidence.p_mid:.2f}; human monitoring continues {cite_str}.".strip()
        text = f"{s1} {s2}"
    else:
        fm_label = insight.failure_mode.name if insight.failure_mode else "developing risk"
        s1 = (
            f"Between {start_str} and {asof_str}, {n_items} related records from {n_types} source types "
            f"accumulated for {fm_label} affecting {ent_names} {cite_str}."
        ).strip()
        s2 = (
            f"Confidence is {insight.confidence.p_mid:.2f} "
            f"(bounds {insight.confidence.p_pess:.2f}-{insight.confidence.p_opt:.2f}) {cite_str}."
        ).strip()
        parts = [s1, s2]
        for tp in insight.temporal_patterns[:2]:
            tp_cite = "".join(f"[{sid}]" for sid in tp.evidence[:2]) or cite_str
            if tp_cite:
                parts.append(f"{tp.text} {tp_cite}.")
        text = " ".join(parts)

    for ev in ev_sorted[:4]:
        key_points.append(f"{ev.source_type}: {_safe_title(ev.title)} (w={ev.weight:.2f}) [{ev.signal_id}].")

    return NarrativePayload(
        text=text,
        key_points=key_points,
        uncertainties=uncertainties,
        source="template",
        model=None,
        prompt_version="template.v1",
        validated=True,
    )
