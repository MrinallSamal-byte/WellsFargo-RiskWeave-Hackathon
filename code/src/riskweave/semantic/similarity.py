"""Similarity ranking for insights and intake duplicate/pattern detection (RW-08)."""

from __future__ import annotations

import math
import re
from typing import Any, Sequence

from riskweave.models.common import ReviewActionType
from riskweave.models.insight import Insight
from riskweave.models.records import Signal
from riskweave.models.review import ReviewAction
from riskweave.semantic.tfidf_matcher import SemanticMatcher

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _token_jaccard(a: str, b: str) -> float:
    ta = set(_TOKEN_RE.findall(a.lower()))
    tb = set(_TOKEN_RE.findall(b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def _text_similarity(a: str, b: str, matcher: SemanticMatcher | None) -> float:
    if not a.strip() or not b.strip():
        return 0.0
    if matcher is not None:
        return max(0.0, min(1.0, matcher.similarity(a, b)))
    return _token_jaccard(a, b)


def _entity_jaccard(ents_a: set[str], ents_b: set[str]) -> float:
    if not ents_a or not ents_b:
        return 0.0
    return len(ents_a & ents_b) / float(len(ents_a | ents_b))


def _cosine_counts(counts_a: dict[str, int], counts_b: dict[str, int]) -> float:
    if not counts_a or not counts_b:
        return 0.0
    keys = set(counts_a) | set(counts_b)
    dot = sum(counts_a.get(k, 0) * counts_b.get(k, 0) for k in keys)
    na = math.sqrt(sum(v * v for v in counts_a.values()))
    nb = math.sqrt(sum(v * v for v in counts_b.values()))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


def insight_text_blob(ins: Insight) -> str:
    """Build concise representative text for semantic similarity comparison."""
    parts = [ins.title]
    if ins.failure_mode and ins.failure_mode.name:
        parts.append(ins.failure_mode.name)
    if ins.narrative and ins.narrative.text:
        parts.append(ins.narrative.text)
    for ev in ins.evidence[:6]:
        if ev.title:
            parts.append(ev.title)
    return " ".join(p for p in parts if p)


def insight_source_counts(ins: Insight) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ev in ins.evidence:
        st = str(ev.source_type)
        counts[st] = counts.get(st, 0) + 1
    return counts


def _effective_dismiss_info(actions: Sequence[ReviewAction] | None) -> tuple[str | None, str | None]:
    if not actions:
        return None, None
    for act in reversed(actions):
        if act.action == ReviewActionType.DISMISS:
            return act.reason_code, act.reason_text
    return None, None


def rank_similar_insights(
    *,
    target_title: str,
    target_text: str,
    target_entities: set[str],
    target_fm_id: str | None = None,
    target_sources: dict[str, int] | None = None,
    candidates: Sequence[Insight],
    actions_by_insight: dict[str, list[ReviewAction]] | None = None,
    exclude_insight_id: str | None = None,
    matcher: SemanticMatcher | None = None,
    limit: int = 5,
    min_score: float = 0.12,
) -> list[dict[str, Any]]:
    """Rank insights by shared entities, semantic narrative overlap, FM match, and source profile."""
    query_blob = f"{target_title} {target_text}".strip()
    has_sources = bool(target_sources)
    scored: list[dict[str, Any]] = []

    for cand in candidates:
        if exclude_insight_id and cand.insight_id == exclude_insight_id:
            continue
        cand_entities = {e.id for e in cand.affected_entities}
        cand_blob = insight_text_blob(cand)
        text_sim = _text_similarity(query_blob, cand_blob, matcher)
        entity_sim = _entity_jaccard(target_entities, cand_entities)
        cand_fm = cand.failure_mode.id if cand.failure_mode else None
        fm_match = 1.0 if (target_fm_id and cand_fm and target_fm_id == cand_fm) else 0.0
        source_sim = _cosine_counts(target_sources, insight_source_counts(cand)) if has_sources else 0.0

        if has_sources:
            sim = 0.40 * entity_sim + 0.35 * text_sim + 0.15 * fm_match + 0.10 * source_sim
        elif target_entities:
            ent_contain = len(target_entities & cand_entities) / float(len(target_entities))
            ent_blend = 0.65 * ent_contain + 0.35 * entity_sim
            sim = 0.55 * ent_blend + 0.35 * text_sim + 0.10 * fm_match
        else:
            sim = text_sim

        if sim < min_score:
            continue

        shared = sorted(target_entities & cand_entities)
        reasons: list[str] = []
        if shared:
            reasons.append(f"{len(shared)} shared entit{'y' if len(shared) == 1 else 'ies'} ({', '.join(shared[:3])})")
        if text_sim >= 0.15:
            reasons.append(f"{round(text_sim * 100)}% text overlap")
        if fm_match > 0.0 and cand.failure_mode:
            reasons.append(f"same failure mode ({cand.failure_mode.id})")
        if has_sources and source_sim >= 0.40:
            reasons.append("similar signal mix")

        dismiss_code, dismiss_text = _effective_dismiss_info(
            (actions_by_insight or {}).get(cand.insight_id)
        )
        theme_ref = (
            cand.failure_mode.risk_theme
            if cand.failure_mode and cand.failure_mode.risk_theme
            else (cand.novel_meta.suggested_theme if cand.novel_meta else None)
        )

        scored.append(
            {
                "insight_id": cand.insight_id,
                "hypothesis_id": cand.hypothesis_id,
                "title": cand.title,
                "state": str(cand.state),
                "review_status": str(cand.review_status),
                "dismiss_reason_code": dismiss_code,
                "dismiss_reason_text": dismiss_text,
                "failure_mode_id": cand_fm,
                "failure_mode_name": cand.failure_mode.name if cand.failure_mode else None,
                "risk_theme_id": theme_ref.id if theme_ref else None,
                "risk_theme_name": theme_ref.name if theme_ref else None,
                "p_mid": round(cand.confidence.p_mid, 4),
                "similarity": round(sim, 4),
                "text_sim": round(text_sim, 4),
                "entity_sim": round(entity_sim, 4),
                "source_sim": round(source_sim, 4),
                "shared_entities": shared,
                "reason": " · ".join(reasons) if reasons else "Semantic & structural overlap",
            }
        )

    scored.sort(key=lambda item: (-item["similarity"], -item["p_mid"], item["insight_id"]))
    return scored[: max(1, min(limit, 20))]


def find_matching_signals(
    *,
    query_text: str,
    target_entities: set[str],
    signals: Sequence[Signal],
    matcher: SemanticMatcher | None = None,
    limit: int = 5,
    min_score: float = 0.22,
) -> list[dict[str, Any]]:
    """Rank recent non-retracted signals matching a proposed manual intake report."""
    scored: list[dict[str, Any]] = []
    for sig in signals:
        if sig.retracted:
            continue
        sig_ents = {eid for vals in sig.entity_refs.values() for eid in vals}
        sig_blob = f"{sig.title} {sig.description}".strip()
        text_sim = _text_similarity(query_text, sig_blob, matcher)
        shared = sorted(target_entities & sig_ents) if target_entities else []
        ent_score = len(shared) / float(len(target_entities)) if target_entities else 0.0

        combined = (0.55 * text_sim + 0.45 * ent_score) if target_entities else text_sim
        if combined < min_score:
            continue

        scored.append(
            {
                "signal_id": sig.signal_id,
                "source_type": str(sig.source_type),
                "source_record_id": sig.source_record_id,
                "title": sig.title,
                "event_time": sig.event_time.isoformat(),
                "severity": round(float(sig.severity), 3),
                "similarity": round(combined, 4),
                "shared_entities": shared,
            }
        )

    scored.sort(key=lambda item: (-item["similarity"], item["event_time"]), reverse=False)
    # Sort descending by similarity, then descending by event_time
    scored.sort(key=lambda item: item["event_time"], reverse=True)
    scored.sort(key=lambda item: item["similarity"], reverse=True)
    return scored[: max(1, min(limit, 20))]
