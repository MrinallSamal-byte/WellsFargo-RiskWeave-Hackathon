"""Control assurance advisor & coverage gap analytics (RW-03)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from riskweave.db.repositories import ReferenceRepo, SignalRepo
from riskweave.db.schema import raw_record
from riskweave.db.session import get_connection
from riskweave.graph.store import GraphStore
from riskweave.models.common import EntityType, SourceType, ensure_utc
from riskweave.models.insight import Insight
from riskweave.models.records import Signal


def _control_period_end(test_sig: Signal, store: GraphStore) -> datetime:
    if hasattr(store, "engine"):
        with get_connection(store.engine) as conn:
            row = conn.execute(
                select(raw_record.c.payload_json)
                .where(raw_record.c.source_record_id == test_sig.source_record_id)
                .order_by(raw_record.c.version.desc())
            ).first()
            if row:
                payload = json.loads(row[0])
                pe = payload.get("period_end")
                if pe:
                    try:
                        return ensure_utc(pe)
                    except Exception:  # noqa: BLE001
                        pass
    return test_sig.event_time


def recommend_controls_for_insight(
    insight: Insight,
    graph: GraphStore,
    signal_repo: SignalRepo,
    *,
    sim_now: datetime,
    rules: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Recommend targeted control tests per Insight when stale, overdue, partial, or implicated."""
    if insight.failure_mode is None:
        return []

    utc_now = ensure_utc(sim_now)
    fm_id = insight.failure_mode.id
    g = graph.g
    scope_ents = {e.id for e in insight.affected_entities}
    if fm_id not in g:
        return []

    overdue_factor = float((rules or {}).get("control_advisor", {}).get("overdue_factor", 2.0))
    all_tests = signal_repo.list_window(end=utc_now, available_until=utc_now, source_type=SourceType.CONTROL_TEST)
    latest_by_ctrl: dict[str, Signal] = {}
    for t in all_tests:
        for cid in t.entity_refs.get("control", []):
            prev = latest_by_ctrl.get(cid)
            if prev is None or t.event_time > prev.event_time:
                latest_by_ctrl[cid] = t

    ev_text = " ".join(ev.title.lower() for ev in insight.evidence)
    ev_ctrls = {
        c
        for ev in insight.evidence
        for c in ([ev.source_record_id] + [tok for tok in ev.title.split()])
    }
    first_sig = insight.timing.first_signal_at
    latest_sig = max((ev.event_time for ev in insight.evidence), default=first_sig)
    recs: list[dict[str, Any]] = []

    for cid, _, ed in sorted(g.in_edges(fm_id, data=True), key=lambda x: x[0]):
        if ed.get("rel") != "MITIGATES":
            continue
        cdata = g.nodes.get(cid, {})
        c_props = cdata.get("props", {})
        c_name = str(cdata.get("label", cid))
        operates = {
            dst
            for _, dst, od in g.out_edges(cid, data=True)
            if od.get("rel") == "OPERATES_ON"
        }
        in_scope = bool((operates & scope_ents) or (cid in scope_ents))
        if not in_scope and not (cid in ev_ctrls or cid.lower() in ev_text):
            continue

        reasons: list[str] = []
        latest = latest_by_ctrl.get(cid)
        if latest is not None:
            st_low = (latest.status or "").strip().lower()
            p_end = _control_period_end(latest, graph)
            if st_low == "effective" and (p_end < first_sig or p_end < latest_sig):
                reasons.append("STALE_TEST")
            if st_low in {"partially effective", "ineffective"}:
                reasons.append("PARTIAL_RESULT")
            freq_days = float(c_props.get("frequency_days", 30) or 30)
            if (utc_now - latest.event_time).total_seconds() / 86400.0 > freq_days * overdue_factor:
                reasons.append("OVERDUE")
        else:
            reasons.append("OVERDUE")

        # Directly implicated by issue/defect or strong semantic mention
        for ev in insight.evidence:
            if ev.source_type in {SourceType.ISSUE, SourceType.DEFECT, SourceType.CONTROL_TEST}:
                if cid in ev.title or cid in ev.link.path or cid in g.neighbors(ev.signal_id):
                    if "IMPLICATED_BY_EVIDENCE" not in reasons:
                        reasons.append("IMPLICATED_BY_EVIDENCE")
                    break

        if reasons:
            priority = "HIGH" if ("IMPLICATED_BY_EVIDENCE" in reasons or "PARTIAL_RESULT" in reasons or "STALE_TEST" in reasons) else "MEDIUM"
            recs.append(
                {
                    "control_id": cid,
                    "control_name": c_name,
                    "priority": priority,
                    "reasons": reasons,
                    "reason": (
                        f"Ad-hoc test of {cid} ({c_name}) covering {first_sig.strftime('%Y-%m-%d')} to {utc_now.strftime('%Y-%m-%d')} "
                        f"[{', '.join(reasons)}]"
                    ),
                }
            )

    recs.sort(key=lambda r: (0 if r["priority"] == "HIGH" else 1, r["control_id"]))
    return recs


def compute_controls_assurance(
    graph: GraphStore,
    ref_repo: ReferenceRepo,
    signal_repo: SignalRepo,
    *,
    sim_now: datetime,
    rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Portfolio control coverage gaps, overdue checks, and effectiveness mismatches (RW-03b)."""
    utc_now = ensure_utc(sim_now)
    ca_cfg = (rules or {}).get("control_advisor", {})
    overdue_factor = float(ca_cfg.get("overdue_factor", 2.0))
    mismatch_ratio = float(ca_cfg.get("mismatch_ratio", 2.0))

    controls = ref_repo.list_all(EntityType.CONTROL)
    fms = ref_repo.list_all(EntityType.FAILURE_MODE)
    all_tests = signal_repo.list_window(end=utc_now, available_until=utc_now, source_type=SourceType.CONTROL_TEST)
    latest_by_ctrl: dict[str, Signal] = {}
    for t in all_tests:
        for cid in t.entity_refs.get("control", []):
            prev = latest_by_ctrl.get(cid)
            if prev is None or t.event_time > prev.event_time:
                latest_by_ctrl[cid] = t

    win_30 = utc_now - timedelta(days=30)
    win_60 = utc_now - timedelta(days=60)
    recent_harms = signal_repo.list_window(start=win_60, end=utc_now, available_until=utc_now)

    fm_gaps: list[dict[str, Any]] = []
    for fm in fms:
        mitigating = [
            c
            for c in controls
            if fm.entity_id in c.attributes.get("mitigates", [])
        ]
        detective = [
            c
            for c in mitigating
            if str(c.attributes.get("control_type", "")).lower() == "detective"
        ]
        if not mitigating:
            fm_gaps.append({"failure_mode_id": fm.entity_id, "name": fm.name, "gap": "NO_CONTROL"})
        elif not detective:
            fm_gaps.append({"failure_mode_id": fm.entity_id, "name": fm.name, "gap": "NO_DETECTIVE_CONTROL"})

    owner_counts: dict[str, int] = {}
    for c in controls:
        ou = str(c.attributes.get("owner_ou", "UNASSIGNED"))
        owner_counts[ou] = owner_counts.get(ou, 0) + 1

    control_rows: list[dict[str, Any]] = []
    for c in controls:
        latest = latest_by_ctrl.get(c.entity_id)
        freq = float(c.attributes.get("frequency_days", 30) or 30)
        operates = set(c.attributes.get("operates_on", []))
        days_since = (
            round((utc_now - latest.event_time).total_seconds() / 86400.0, 1)
            if latest is not None
            else None
        )
        flags: list[str] = []
        if days_since is None or days_since > freq * overdue_factor:
            flags.append("OVERDUE")

        last_30 = 0
        prev_30 = 0
        for s in recent_harms:
            if s.source_type not in {SourceType.INCIDENT, SourceType.ANOMALY_EPISODE}:
                continue
            s_ents = {eid for lst in s.entity_refs.values() for eid in lst}
            if not (s_ents & operates):
                continue
            if s.event_time >= win_30:
                last_30 += 1
            else:
                prev_30 += 1

        if latest and (latest.status or "").strip().lower() == "effective" and last_30 >= max(2, int(mismatch_ratio * max(1, prev_30))):
            flags.append("EFFECTIVENESS_MISMATCH")

        ou = str(c.attributes.get("owner_ou", "UNASSIGNED"))
        if owner_counts.get(ou, 0) >= 3:
            flags.append("OWNER_CONCENTRATION")

        control_rows.append(
            {
                "control_id": c.entity_id,
                "name": c.name,
                "owner_ou": ou,
                "control_type": c.attributes.get("control_type", ""),
                "mitigates": c.attributes.get("mitigates", []),
                "operates_on": sorted(operates),
                "last_test_date": latest.event_time.strftime("%Y-%m-%d") if latest else None,
                "last_result": latest.status if latest else "Never Tested",
                "days_since_test": days_since,
                "evidence_pressure_30d": last_30,
                "flags": flags,
            }
        )

    return {
        "as_of": utc_now.isoformat().replace("+00:00", "Z"),
        "controls": control_rows,
        "failure_mode_gaps": fm_gaps,
        "owner_concentration": owner_counts,
    }
