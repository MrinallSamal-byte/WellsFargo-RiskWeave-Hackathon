"""Feature extraction for candidate hypotheses (PLAN.md §13.4)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Sequence

from riskweave.detection.evidence import DERIVED_TYPES, WeightedEvidence, counted_source_type, origin_source_type
from riskweave.graph.store import GraphStore
from riskweave.models.common import SourceType
from riskweave.models.graph import CounterInfo
from riskweave.models.records import Signal
from riskweave.models.temporal import DataGap
from riskweave.temporal.trend import rate_ratio_test, severity_trend


@dataclass(frozen=True)
class FeatureResult:
    features: dict[str, float]
    n_contra: int
    n_items_w01: int
    n_types: int
    span_days: float
    max_single_share: float
    non_derived_count: int
    rate_ratio: float
    rate_ratio_p: float
    severity_tau: float
    severity_p: float
    active_days_14: int
    recurrences: int


def compute_features(
    *,
    weighted_items: Sequence[WeightedEvidence],
    counter_items: Sequence[CounterInfo],
    sim_now: datetime,
    rules: dict[str, Any],
    fm_id: str | None = None,
    scope_entities: set[str] | None = None,
    store: GraphStore | None = None,
    all_window_signals: Sequence[Signal] = (),
    data_gaps: Sequence[DataGap] = (),
    n_contra_edges: int = 0,
) -> FeatureResult:
    """Compute all normalized [0,1] features and metadata required by scoring & gates."""
    win_cfg = rules.get("windows", {})
    tmp_cfg = rules.get("temporal", {})
    k_acc = float(rules.get("k_acc", 2.0))
    counter_k = float(rules.get("counter_k", 1.5))
    recent_days = int(win_cfg.get("recent_days", 7))
    prior_days = int(win_cfg.get("prior_days", 14))
    pers_days = int(win_cfg.get("persistence_days", 14))
    rr_p_thresh = float(tmp_cfg.get("rr_p", 0.10))
    rr_min_recent = int(tmp_cfg.get("rr_min_recent", 3))
    mk_p_thresh = float(tmp_cfg.get("mk_p", 0.20))

    positive_items = [it for it in weighted_items if it.weight > 0.0]
    total_w = sum(it.weight for it in positive_items)
    f_acc = 1.0 - math.exp(-total_w / max(k_acc, 1e-6))

    # f_div: distinct source types with sum(w) >= 0.1 (CHANGE and BUSINESS_EVENT excluded)
    raw_types = {it.signal.source_type for it in positive_items if it.signal.source_type not in DERIVED_TYPES}
    weight_by_type: dict[SourceType, float] = {}
    for it in positive_items:
        st = counted_source_type(it.signal, raw_types)
        if st in {SourceType.CHANGE, SourceType.BUSINESS_EVENT}:
            continue
        weight_by_type[st] = weight_by_type.get(st, 0.0) + it.weight
    n_types = sum(1 for val in weight_by_type.values() if val >= 0.10)
    f_div = min(1.0, max(0, n_types - 1) / 3.0)

    # f_indep: distinct source_systems. A summary of records already in evidence belongs to their system.
    def _own_system(sig: Signal) -> str:
        return next((f.split(":", 1)[1] for f in sig.flags if f.startswith("src_sys:")), str(sig.source_type))

    system_of_type = {
        it.signal.source_type: _own_system(it.signal)
        for it in positive_items
        if it.signal.source_type not in DERIVED_TYPES
    }
    systems: set[str] = set()
    for it in positive_items:
        if it.weight < 0.02:
            continue
        own = _own_system(it.signal)
        derived = it.signal.source_type in DERIVED_TYPES
        systems.add(system_of_type.get(origin_source_type(it.signal), own) if derived else own)
    f_indep = min(1.0, max(0, len(systems) - 1) / 3.0)

    # f_pers: active days in last 14 days + episode recurrences
    pers_start = sim_now - timedelta(days=pers_days)
    active_days_set: set[str] = set()
    max_recur = 0
    for it in positive_items:
        if it.weight < 0.03:
            continue
        sig = it.signal
        if sig.source_type in {SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE}:
            max_recur = max(max_recur, int(sig.metrics.get("recurrence", 0.0)))
            s_day = max(pers_start.date(), sig.event_time.date())
            e_day = min(sim_now.date(), (sig.event_end or sig.event_time).date())
            cur_d = s_day
            while cur_d <= e_day:
                active_days_set.add(cur_d.isoformat())
                cur_d += timedelta(days=1)
        elif sig.event_time >= pers_start:
            active_days_set.add(sig.event_time.date().isoformat())

    active_days_14 = len(active_days_set)
    f_pers = min(1.0, (active_days_14 / 7.0) * (1.0 + 0.15 * min(max_recur, 2)))

    # f_trend: 0.6 * RRterm + 0.4 * SEVterm
    recent_cutoff = sim_now - timedelta(days=recent_days)
    prior_cutoff = recent_cutoff - timedelta(days=prior_days)
    k_recent = 0
    k_prior = 0
    times_sev: list[datetime] = []
    vals_sev: list[float] = []
    for it in positive_items:
        if it.weight < 0.02:
            continue
        sig = it.signal
        times_sev.append(sig.event_time)
        vals_sev.append(sig.severity)
        if sig.source_type in {SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE}:
            # Episodes represent multi-day active spans; count active days overlapping each window
            s_d = sig.event_time.date()
            e_d = (sig.event_end or sig.event_time).date()
            cur = s_d
            while cur <= e_d:
                cur_dt = datetime(cur.year, cur.month, cur.day, tzinfo=sim_now.tzinfo)
                if cur_dt >= recent_cutoff:
                    k_recent += 1
                elif cur_dt >= prior_cutoff:
                    k_prior += 1
                cur += timedelta(days=1)
        else:
            if sig.event_time >= recent_cutoff:
                k_recent += 1
            elif sig.event_time >= prior_cutoff:
                k_prior += 1

    rr_res = rate_ratio_test(k_recent, float(recent_days), k_prior, float(prior_days))
    if rr_res.p_value < rr_p_thresh and k_recent >= rr_min_recent and rr_res.rate_ratio > 1.0:
        rr_term = min(1.0, math.log2(rr_res.rate_ratio) / 2.0)
    else:
        rr_term = 0.0

    mk_res = severity_trend(times_sev, vals_sev)
    sev_term = max(0.0, mk_res.tau) if mk_res.p_value < mk_p_thresh else 0.0
    f_trend = 0.6 * rr_term + 0.4 * sev_term

    # f_ctrl: control weakness on mitigating controls
    f_ctrl = 0.0
    mitigating_controls: set[str] = set()
    if store is not None and fm_id is not None and fm_id in store.g:
        for src_c, _, data in store.g.in_edges(fm_id, data=True):
            if data.get("rel") == "MITIGATES":
                mitigating_controls.add(src_c)

    for it in positive_items:
        sig = it.signal
        if sig.source_type == SourceType.CONTROL_TEST:
            st_low = (sig.status or "").strip().lower()
            if st_low == "ineffective":
                f_ctrl = max(f_ctrl, 0.90)
            elif st_low == "partially effective":
                f_ctrl = max(f_ctrl, 0.60)
            elif st_low == "not tested":
                f_ctrl = max(f_ctrl, 0.30)
        elif sig.source_type == SourceType.ISSUE and (sig.status or "").lower() not in {"closed", "resolved"}:
            if sig.entity_refs.get("control"):
                f_ctrl = max(f_ctrl, 0.50)
        elif sig.source_type == SourceType.KRI:
            # Check if KRI monitors a mitigating control
            for kid in sig.entity_refs.get("kri", []):
                is_ctrl_kri = False
                if store is not None and kid in store.g:
                    for _, dst, data in store.g.out_edges(kid, data=True):
                        if data.get("rel") == "MONITORS" and (
                            dst in mitigating_controls or store.g.nodes.get(dst, {}).get("node_type") == "Control"
                        ):
                            is_ctrl_kri = True
                if is_ctrl_kri:
                    rag = (sig.status or "").lower()
                    if rag == "red":
                        f_ctrl = max(f_ctrl, 0.70)
                    elif rag == "amber":
                        f_ctrl = max(f_ctrl, 0.40)

    # f_spread: distinct apps/processes/vendors/controls in scope
    entities_in_scope = set(scope_entities or set())
    if not entities_in_scope:
        for it in positive_items:
            for rtype, vals in it.signal.entity_refs.items():
                if rtype in {"application", "process", "vendor", "control"}:
                    entities_in_scope.update(vals)
    f_spread = min(1.0, max(0, len(entities_in_scope) - 1) / 4.0)

    # f_impact: ORE loss / customers affected / complaint burst
    total_loss = 0.0
    max_cust = 0.0
    max_burst_impact = 0.0
    for it in positive_items:
        sig = it.signal
        if sig.source_type == SourceType.ORE:
            total_loss += float(sig.metrics.get("gross_loss_amount", 0.0) or 0.0)
        if sig.source_type == SourceType.INCIDENT:
            max_cust = max(max_cust, float(sig.metrics.get("customers_affected", 0.0) or 0.0))
        if sig.source_type == SourceType.BURST_EPISODE and "burst_source:COMPLAINT" in sig.flags:
            max_burst_impact = max(max_burst_impact, sig.severity * it.explained_term)
    loss_score = min(1.0, math.log10(max(1.0, total_loss)) / 6.0) if total_loss > 0.0 else 0.0
    cust_score = min(1.0, max_cust / 5000.0) if max_cust > 0.0 else 0.0
    f_impact = max(loss_score, cust_score, max_burst_impact)

    # f_counter: counter-evidence + 0.5 * EXPLAINED_BY removed weight
    explained_removed = sum(
        (it.weight / max(it.explained_term, 1e-6)) - it.weight
        for it in positive_items
        if it.explained_conf >= 0.80
    )
    sum_cw = sum(c.weight for c in counter_items) + 0.5 * explained_removed
    f_counter = 1.0 - math.exp(-sum_cw / max(counter_k, 1e-6))

    # f_quality (not in logit)
    late_count = sum(1 for it in positive_items if "LATE_ARRIVAL" in it.signal.flags)
    unresolved_count = sum(1 for it in positive_items if "UNRESOLVED_ENTITY" in it.signal.flags)
    total_missing_pts = sum(g.missing_points for g in data_gaps)
    expected_pts = max(24 * max(1, len(entities_in_scope)), total_missing_pts)
    missing_frac = min(1.0, total_missing_pts / float(expected_pts)) if total_missing_pts > 0 else 0.0
    f_quality = max(0.0, min(1.0, 1.0 - missing_frac - 0.05 * late_count - 0.10 * unresolved_count))

    # Gate inputs
    items_w01 = [it for it in positive_items if it.weight >= 0.10]
    n_items_w01 = len(items_w01)
    if items_w01:
        t_min = min(it.signal.event_time for it in items_w01)
        t_max = max(it.signal.event_time for it in items_w01)
        span_days = (t_max - t_min).total_seconds() / 86400.0
    elif len(positive_items) >= 2:
        t_min = min(it.signal.event_time for it in positive_items)
        t_max = max(it.signal.event_time for it in positive_items)
        span_days = (t_max - t_min).total_seconds() / 86400.0
    else:
        span_days = 0.0

    max_single_share = max((it.weight / total_w for it in positive_items), default=0.0) if total_w > 0 else 0.0
    non_derived_count = sum(
        1
        for it in items_w01
        if it.signal.source_type not in {SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE}
    )

    feats = {
        "f_acc": round(f_acc, 4),
        "f_div": round(f_div, 4),
        "f_indep": round(f_indep, 4),
        "f_pers": round(f_pers, 4),
        "f_trend": round(f_trend, 4),
        "f_ctrl": round(f_ctrl, 4),
        "f_spread": round(f_spread, 4),
        "f_impact": round(f_impact, 4),
        "f_counter": round(f_counter, 4),
        "f_quality": round(f_quality, 4),
    }
    return FeatureResult(
        features=feats,
        n_contra=max(n_contra_edges, sum(1 for c in counter_items if c.counter_type in {"EFFECTIVE_CONTROL_TEST", "VENDOR_OPERATIONAL_NOTICE", "KRI_GREEN"})),
        n_items_w01=n_items_w01,
        n_types=n_types,
        span_days=round(span_days, 3),
        max_single_share=round(max_single_share, 4),
        non_derived_count=non_derived_count,
        rate_ratio=round(rr_res.rate_ratio, 3),
        rate_ratio_p=round(rr_res.p_value, 5),
        severity_tau=round(mk_res.tau, 3),
        severity_p=round(mk_res.p_value, 5),
        active_days_14=active_days_14,
        recurrences=max_recur,
    )
