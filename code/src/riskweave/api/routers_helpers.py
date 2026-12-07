"""Operator decision-support endpoints: similar cases, duplicate intake check, portfolio heatmap, and what-if simulation."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from riskweave.api.deps import get_services, parse_optional_dt, validate_safe_id
from riskweave.errors import NotFoundError
from riskweave.explain.sensitivity import simulate_insight_whatif
from riskweave.models.common import EntityType, HypothesisState, ReviewActionType, ReviewStatus, serialize_utc
from riskweave.models.insight import Insight
from riskweave.models.review import ReviewAction
from riskweave.semantic.similarity import (
    find_matching_signals,
    insight_source_counts,
    insight_text_blob,
    rank_similar_insights,
)

router = APIRouter(prefix="/api", tags=["helpers"])

_ACTIVE_STATES = frozenset(
    {
        HypothesisState.EMERGING,
        HypothesisState.NEEDS_INVESTIGATION,
        HypothesisState.NOVEL_CANDIDATE,
        HypothesisState.WATCH,
        HypothesisState.RESOLVING,
    }
)

_ACTION_TO_STATUS = {
    ReviewActionType.ACKNOWLEDGE: ReviewStatus.ACKNOWLEDGED,
    ReviewActionType.START_INVESTIGATION: ReviewStatus.IN_INVESTIGATION,
    ReviewActionType.REQUEST_INFO: ReviewStatus.IN_INVESTIGATION,
    ReviewActionType.ESCALATE: ReviewStatus.ESCALATED,
    ReviewActionType.APPROVE_ESCALATION: ReviewStatus.ESCALATED,
    ReviewActionType.DISMISS: ReviewStatus.DISMISSED,
    ReviewActionType.CONFIRM: ReviewStatus.CONFIRMED,
    ReviewActionType.REOPEN: ReviewStatus.IN_INVESTIGATION,
}


class IntakeSimilarRequest(BaseModel):
    title: str = ""
    description: str = ""
    entity_ids: list[str] = Field(default_factory=list)
    as_of: str | None = None
    limit: int = Field(default=5, ge=1, le=20)


class WhatIfRequest(BaseModel):
    exclude_signal_ids: list[str] = Field(default_factory=list)
    ignore_counter_evidence: bool = False
    extra_counter_weight: float = Field(default=0.0, ge=0.0, le=5.0)
    simulate_ctrl_red: bool = False
    as_of: str | None = None


def _asof_review_status(ins: Insight, actions: list[ReviewAction]) -> ReviewStatus:
    """Derive review status solely from actions recorded on/before eff_as_of."""
    status = ReviewStatus.UNREVIEWED
    for act in actions:
        mapped = _ACTION_TO_STATUS.get(act.action)
        if mapped is not None:
            status = mapped
    return status


def _asof_insights_and_actions(
    services: dict[str, Any],
    eff_as_of: datetime,
    *,
    is_historical: bool,
) -> tuple[list[Insight], dict[str, list[ReviewAction]]]:
    """Load insights visible at eff_as_of with zero future review leakage."""
    ins_repo = services["repos"]["insight"]
    rev_repo = services["repos"]["review"]
    heads = ins_repo.list_all()
    items: list[Insight] = []
    actions_map: dict[str, list[ReviewAction]] = {}
    for head in heads:
        cur = ins_repo.get(head.insight_id, as_of=eff_as_of) if is_historical else head
        if cur is None:
            continue
        acts = [a for a in rev_repo.list_for_insight(cur.insight_id) if a.sim_time <= eff_as_of]
        if is_historical:
            cur = cur.model_copy(update={"review_status": _asof_review_status(cur, acts)})
        items.append(cur)
        actions_map[cur.insight_id] = acts
    return items, actions_map


@router.get("/insights/{insight_id}/similar")
def similar_insights(
    request: Request,
    insight_id: str,
    as_of: str | None = None,
    limit: int = Query(default=5, ge=1, le=12),
) -> dict[str, Any]:
    """Rank similar active or historical insights by shared entities, narrative overlap, FM, and source mix."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    sim_now = services["runner"].clock.now
    dt = parse_optional_dt(as_of)
    is_hist = dt is not None and dt < sim_now
    eff_as_of = dt or sim_now

    ins_repo = services["repos"]["insight"]
    target = ins_repo.get(insight_id, as_of=eff_as_of if is_hist else None)
    if target is None:
        raise NotFoundError(f"Insight {insight_id} not found")

    candidates, actions_map = _asof_insights_and_actions(services, eff_as_of, is_historical=is_hist)
    items = rank_similar_insights(
        target_title=target.title,
        target_text=insight_text_blob(target),
        target_entities={e.id for e in target.affected_entities},
        target_fm_id=target.failure_mode.id if target.failure_mode else None,
        target_sources=insight_source_counts(target),
        candidates=candidates,
        actions_by_insight=actions_map,
        exclude_insight_id=target.insight_id,
        matcher=services.get("matcher"),
        limit=limit,
    )
    return {
        "insight_id": target.insight_id,
        "as_of": serialize_utc(eff_as_of),
        "items": items,
    }


@router.post("/intake/similar")
def intake_similar_check(request: Request, body: IntakeSimilarRequest) -> dict[str, Any]:
    """Check whether a prospective manual report overlaps active insights or recent signals."""
    services = get_services(request)
    sim_now = services["runner"].clock.now
    dt = parse_optional_dt(body.as_of)
    is_hist = dt is not None and dt < sim_now
    eff_as_of = dt or sim_now

    query_blob = f"{body.title} {body.description}".strip()
    target_entities = {eid.strip() for eid in body.entity_ids if eid.strip()}
    matcher = services.get("matcher")

    candidates, actions_map = _asof_insights_and_actions(services, eff_as_of, is_historical=is_hist)
    similar = rank_similar_insights(
        target_title=body.title,
        target_text=body.description,
        target_entities=target_entities,
        candidates=candidates,
        actions_by_insight=actions_map,
        matcher=matcher,
        limit=body.limit,
        min_score=0.14,
    )

    sig_repo = services["repos"]["signal"]
    lookback = int(services["rules"].get("windows", {}).get("lookback_days", 21))
    win_start = eff_as_of - timedelta(days=lookback)
    recent_sigs = sig_repo.list_window(
        start=win_start,
        end=eff_as_of,
        available_until=eff_as_of,
        limit=5000,
    )
    matching_signals = find_matching_signals(
        query_text=query_blob,
        target_entities=target_entities,
        signals=recent_sigs,
        matcher=matcher,
        limit=body.limit,
    )

    suggested_fms: list[dict[str, Any]] = []
    if matcher is not None and len(query_blob) >= 3:
        ref_repo = services["repos"]["reference"]
        for fm_id, conf, terms in matcher.top_fms(query_blob, k=3):
            if conf <= 0.0:
                continue
            ent = ref_repo.get(fm_id)
            suggested_fms.append(
                {
                    "failure_mode_id": fm_id,
                    "name": ent.name if ent else fm_id,
                    "confidence": round(float(conf), 4),
                    "matched_terms": list(terms),
                }
            )

    return {
        "as_of": serialize_utc(eff_as_of),
        "similar_insights": similar,
        "matching_signals": matching_signals,
        "suggested_fms": suggested_fms,
    }


@router.get("/portfolio")
def portfolio_matrix(request: Request, as_of: str | None = None) -> dict[str, Any]:
    """Aggregate active and watched risks across Risk Themes x Accountable Org Units (RW-15)."""
    services = get_services(request)
    sim_now = services["runner"].clock.now
    dt = parse_optional_dt(as_of)
    is_hist = dt is not None and dt < sim_now
    eff_as_of = dt or sim_now
    prev_cutoff = eff_as_of - timedelta(days=7)

    ref_repo = services["repos"]["reference"]
    hypo_repo = services["repos"]["hypothesis"]
    graph_g = services["store"].read_view().g

    theme_entities = sorted(ref_repo.list_all(EntityType.RISK_THEME), key=lambda e: e.entity_id)
    org_entities = sorted(ref_repo.list_all(EntityType.ORG_UNIT), key=lambda e: e.entity_id)
    fm_entities = {e.entity_id: e for e in ref_repo.list_all(EntityType.FAILURE_MODE)}

    theme_name_by_id = {e.entity_id: e.name for e in theme_entities}
    org_name_by_id = {e.entity_id: e.name for e in org_entities}

    # Build entity -> owning OrgUnits map from graph OWNS edges + attributes fallback
    owners_of: dict[str, set[str]] = {}
    owned_count: dict[str, int] = {o.entity_id: 0 for o in org_entities}
    for u, v, ed in graph_g.edges(data=True):
        if ed.get("rel") == "OWNS" and u in org_name_by_id:
            owners_of.setdefault(v, set()).add(u)
    for ent in ref_repo.list_all():
        owner_id = ent.attributes.get("owner_org_id")
        if isinstance(owner_id, str) and owner_id in org_name_by_id:
            owners_of.setdefault(ent.entity_id, set()).add(owner_id)
    for orgs in owners_of.values():
        for oid in orgs:
            owned_count[oid] = owned_count.get(oid, 0) + 1

    # FM -> theme_id lookup via attributes and BELONGS_TO edges
    fm_to_theme: dict[str, str] = {}
    for fm_id, fm_ent in fm_entities.items():
        tid = fm_ent.attributes.get("risk_theme_id")
        if isinstance(tid, str) and tid:
            fm_to_theme[fm_id] = tid
    for u, v, ed in graph_g.edges(data=True):
        if ed.get("rel") == "BELONGS_TO" and v in theme_name_by_id:
            fm_to_theme[u] = v

    # Cache 7d delta per hypothesis using history <= eff_as_of
    delta_by_hyp: dict[str, float | None] = {}
    latest_snap_by_hyp: dict[str, Any] = {}
    for hrec in hypo_repo.list_hypotheses():
        snaps = [s for s in hypo_repo.history(hrec.hypothesis_id) if s.tick <= eff_as_of]
        if not snaps:
            continue
        snaps.sort(key=lambda s: s.tick)
        latest = snaps[-1]
        latest_snap_by_hyp[hrec.hypothesis_id] = latest
        prior = next((s for s in reversed(snaps) if s.tick <= prev_cutoff), None)
        delta_by_hyp[hrec.hypothesis_id] = round(latest.p_mid - prior.p_mid, 4) if prior is not None else None

    insights, _ = _asof_insights_and_actions(services, eff_as_of, is_historical=is_hist)
    seen_hyps: set[str] = set()
    entries: list[dict[str, Any]] = []

    for ins in insights:
        seen_hyps.add(ins.hypothesis_id)
        if ins.state not in _ACTIVE_STATES:
            continue
        theme_id = (
            ins.failure_mode.risk_theme.id
            if ins.failure_mode and ins.failure_mode.risk_theme
            else (
                ins.novel_meta.suggested_theme.id
                if ins.novel_meta and ins.novel_meta.suggested_theme
                else (fm_to_theme.get(ins.failure_mode.id) if ins.failure_mode else None)
            )
        ) or "UNCLASSIFIED"
        theme_name = theme_name_by_id.get(theme_id, theme_id)
        if theme_id not in theme_name_by_id and ins.failure_mode and ins.failure_mode.risk_theme:
            theme_name = ins.failure_mode.risk_theme.name

        primary_ents = [e.id for e in ins.affected_entities if e.role == "primary"]
        ent_ids = primary_ents or [e.id for e in ins.affected_entities[:2]] or [e.id for e in ins.affected_entities]
        entry_orgs: set[str] = set()
        for eid in ent_ids:
            entry_orgs.update(owners_of.get(eid, set()))
        if not entry_orgs:
            for e in ins.affected_entities:
                entry_orgs.update(owners_of.get(e.id, set()))
        if not entry_orgs:
            entry_orgs = {"UNASSIGNED"}

        entries.append(
            {
                "id": ins.insight_id,
                "insight_id": ins.insight_id,
                "hypothesis_id": ins.hypothesis_id,
                "title": ins.title,
                "state": str(ins.state),
                "review_status": str(ins.review_status),
                "p_mid": round(ins.confidence.p_mid, 4),
                "delta_7d": delta_by_hyp.get(ins.hypothesis_id),
                "theme_id": theme_id,
                "theme_name": theme_name,
                "org_ids": sorted(entry_orgs),
            }
        )

    # Also include watched / sub-threshold hypotheses not already surfaced as an active Insight
    for hrec in hypo_repo.list_hypotheses():
        if hrec.hypothesis_id in seen_hyps:
            continue
        snap = latest_snap_by_hyp.get(hrec.hypothesis_id)
        if snap is None or snap.state not in _ACTIVE_STATES:
            continue
        theme_id = fm_to_theme.get(hrec.failure_mode_id, "UNCLASSIFIED")
        entry_orgs = set()
        for eid in hrec.scope_entities:
            entry_orgs.update(owners_of.get(eid, set()))
        if not entry_orgs:
            entry_orgs = {"UNASSIGNED"}
        fm_ent = fm_entities.get(hrec.failure_mode_id)
        scope_label = ", ".join(hrec.scope_entities[:3]) or hrec.scope_key
        entries.append(
            {
                "id": hrec.hypothesis_id,
                "insight_id": None,
                "hypothesis_id": hrec.hypothesis_id,
                "title": f"{fm_ent.name if fm_ent else hrec.failure_mode_id} — {scope_label}",
                "state": str(snap.state),
                "review_status": "WATCH_ONLY",
                "p_mid": round(snap.p_mid, 4),
                "delta_7d": delta_by_hyp.get(hrec.hypothesis_id),
                "theme_id": theme_id,
                "theme_name": theme_name_by_id.get(theme_id, theme_id),
                "org_ids": sorted(entry_orgs),
            }
        )

    # Collect dynamic row/col lists (always include canonical themes & orgs; add UNCLASSIFIED/UNASSIGNED only if needed)
    themes = [{"id": e.entity_id, "name": e.name} for e in theme_entities]
    if any(x["theme_id"] == "UNCLASSIFIED" for x in entries):
        themes.append({"id": "UNCLASSIFIED", "name": "Unclassified / Novel"})

    orgs = [
        {"id": e.entity_id, "name": e.name, "owned_entities": owned_count.get(e.entity_id, 0)}
        for e in org_entities
    ]
    if any("UNASSIGNED" in x["org_ids"] for x in entries):
        orgs.append({"id": "UNASSIGNED", "name": "Unassigned Scope", "owned_entities": 0})

    cell_buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        for oid in entry["org_ids"]:
            cell_buckets.setdefault((entry["theme_id"], oid), []).append(entry)

    cells: list[dict[str, Any]] = []
    for t in themes:
        for o in orgs:
            bucket = cell_buckets.get((t["id"], o["id"]), [])
            bucket.sort(key=lambda item: (-item["p_mid"], item["id"]))
            max_p = max((b["p_mid"] for b in bucket), default=None)
            top = bucket[0] if bucket else None
            cells.append(
                {
                    "theme_id": t["id"],
                    "org_id": o["id"],
                    "count": len(bucket),
                    "emerging_count": sum(1 for b in bucket if b["state"] == "EMERGING"),
                    "investigate_count": sum(1 for b in bucket if b["state"] == "NEEDS_INVESTIGATION"),
                    "novel_count": sum(1 for b in bucket if b["state"] == "NOVEL_CANDIDATE"),
                    "watch_count": sum(1 for b in bucket if b["state"] == "WATCH"),
                    "resolving_count": sum(1 for b in bucket if b["state"] == "RESOLVING"),
                    "max_p": round(max_p, 4) if max_p is not None else None,
                    "delta_7d": top["delta_7d"] if top else None,
                    "top_item": (
                        {
                            "id": top["id"],
                            "insight_id": top["insight_id"],
                            "hypothesis_id": top["hypothesis_id"],
                            "title": top["title"],
                            "state": top["state"],
                            "p_mid": top["p_mid"],
                        }
                        if top
                        else None
                    ),
                }
            )

    return {
        "as_of": serialize_utc(eff_as_of),
        "themes": themes,
        "orgs": orgs,
        "cells": cells,
        "total_active_entries": len(entries),
    }


@router.post("/insights/{insight_id}/whatif")
def insight_whatif(request: Request, insight_id: str, body: WhatIfRequest) -> dict[str, Any]:
    """Run a non-persisted counterfactual scoring and state check for an Insight."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    sim_now = services["runner"].clock.now
    dt = parse_optional_dt(body.as_of)
    is_hist = dt is not None and dt < sim_now
    eff_as_of = dt or sim_now

    ins_repo = services["repos"]["insight"]
    insight = ins_repo.get(insight_id, as_of=eff_as_of if is_hist else None)
    if insight is None:
        raise NotFoundError(f"Insight {insight_id} not found")

    return simulate_insight_whatif(
        insight=insight,
        signal_repo=services["repos"]["signal"],
        graph=services["store"],
        rules=services["rules"],
        exclude_signal_ids=body.exclude_signal_ids,
        ignore_counter_evidence=body.ignore_counter_evidence,
        extra_counter_weight=body.extra_counter_weight,
        simulate_ctrl_red=body.simulate_ctrl_red,
    )
