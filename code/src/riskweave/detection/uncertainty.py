"""Optimistic/pessimistic uncertainty bounds, Beta CI, and open questions (PLAN.md §13.6)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Sequence

from scipy.stats import beta as beta_dist

from riskweave.detection.evidence import WeightedEvidence, compute_evidence_weight
from riskweave.detection.features import FeatureResult, compute_features
from riskweave.detection.scoring import score
from riskweave.models.common import SourceType
from riskweave.models.detection import UncertaintyReason, UncertaintyResult
from riskweave.models.graph import CounterInfo, LinkInfo
from riskweave.models.records import Signal
from riskweave.models.temporal import DataGap


def _p_to_label(p: float) -> str:
    if p >= 0.75:
        return "High"
    if p >= 0.50:
        return "Moderate"
    if p >= 0.30:
        return "Low"
    return "Minimal"


def compute_uncertainty(
    *,
    fm_id: str,
    scope_entities: set[str],
    weighted_items: Sequence[WeightedEvidence],
    counter_items: Sequence[CounterInfo],
    base_features: FeatureResult,
    p_mid: float,
    sim_now: Any,
    rules: dict[str, Any],
    data_gaps: Sequence[DataGap] = (),
    contradiction_pairs: Sequence[tuple[str, str, str]] = (),
    bias_override: float | None = None,
) -> UncertaintyResult:
    """Compute p_pess, p_opt, 80% Beta posterior interval, structured reasons, and open questions."""
    # 1. p_pess: drop UNRESOLVED_ENTITY evidence, keep all counter-evidence + contradictions at full weight
    pess_items = [
        it for it in weighted_items if "UNRESOLVED_ENTITY" not in it.signal.flags
    ]
    pess_feat = compute_features(
        weighted_items=pess_items,
        counter_items=counter_items,
        sim_now=sim_now,
        rules=rules,
        fm_id=fm_id,
        scope_entities=scope_entities,
        data_gaps=data_gaps,
        n_contra_edges=base_features.n_contra,
    )
    p_pess_raw = score(pess_feat.features, rules, fm_id=fm_id, bias_override=bias_override).p_mid

    # 2. p_opt: restore UNRESOLVED_ENTITY to full link (x2), ignore contradicting counter-evidence,
    # and impute DATA_GAP intervals with adverse synthetic anomaly evidence.
    opt_items: list[WeightedEvidence] = []
    for it in weighted_items:
        sig_eff = it.signal
        if "LATE_ARRIVAL" in sig_eff.flags and sig_eff.available_at > sig_eff.event_time:
            sig_eff = sig_eff.model_copy(update={"event_time": sig_eff.available_at})
        if "UNRESOLVED_ENTITY" in sig_eff.flags or sig_eff is not it.signal:
            link_eff = (
                LinkInfo(
                    confidence=min(1.0, it.link.confidence * 2.0),
                    explicit=it.link.explicit,
                    semantic=it.link.semantic,
                    graph=it.link.graph,
                    path=it.link.path,
                    matched_terms=it.link.matched_terms,
                    disputed=it.link.disputed,
                )
                if "UNRESOLVED_ENTITY" in sig_eff.flags
                else it.link
            )
            opt_items.append(
                compute_evidence_weight(
                    sig_eff,
                    link_eff,
                    sim_now,
                    rules,
                    explained_conf=it.explained_conf,
                    explained_by_label=it.explained_by_label,
                    force_undisputed=("LATE_ARRIVAL" in sig_eff.flags),
                )
            )
        else:
            opt_items.append(it)

    # Impute data gaps as ongoing adverse anomaly episodes (spanning gap start..end)
    nearest_anom_sev = max(
        (it.signal.severity for it in weighted_items if it.signal.source_type == SourceType.ANOMALY_EPISODE),
        default=0.75,
    )
    for idx, gap in enumerate(data_gaps):
        imputed_sig = Signal(
            signal_id=f"SIG-imputed-gap-{idx}",
            source_type=SourceType.ANOMALY_EPISODE,
            source_record_id=f"GAP-{idx}",
            version=1,
            title=f"Imputed adverse telemetry for {gap.entity_id} {gap.metric_id}",
            description="Hypothetical adverse telemetry during missing data interval",
            category=gap.metric_id,
            severity=max(0.90, nearest_anom_sev),
            status="OPEN",
            event_time=gap.end,
            event_end=gap.end,
            available_at=gap.end,
            entity_refs={"application": [gap.entity_id], "metric": [gap.metric_id]},
            metrics={"peak_z": 5.0, "recurrence": 1.0},
            flags=["src_sys:temporal"],
        )
        opt_items.append(
            compute_evidence_weight(
                imputed_sig,
                LinkInfo(confidence=0.95, graph=0.95),
                sim_now,
                rules,
            )
        )

    # In p_opt, ignore contradicting counter-evidence (Effective controls, vendor operational notice, KRI green, retracted)
    non_contra_counters = [
        c
        for c in counter_items
        if c.counter_type not in {"EFFECTIVE_CONTROL_TEST", "VENDOR_OPERATIONAL_NOTICE", "KRI_GREEN", "RETRACTED_OR_FALSE_POSITIVE"}
    ]
    opt_feat = compute_features(
        weighted_items=opt_items,
        counter_items=non_contra_counters,
        sim_now=sim_now,
        rules=rules,
        fm_id=fm_id,
        scope_entities=scope_entities,
        data_gaps=[],
        n_contra_edges=0,
    )
    p_opt_raw = score(opt_feat.features, rules, fm_id=fm_id, bias_override=bias_override).p_mid

    # Guarantee invariant p_pess <= p_mid <= p_opt
    p_pess = round(min(p_pess_raw, p_mid), 6)
    p_opt = round(max(p_opt_raw, p_mid), 6)

    # 3. Beta posterior 10th-90th percentile interval
    n_eff = min(20.0, float(base_features.n_items_w01)) * base_features.features.get("f_quality", 1.0)
    alpha = 1.0 + p_mid * n_eff
    beta_p = 1.0 + (1.0 - p_mid) * n_eff
    ci_low = round(float(beta_dist.ppf(0.10, alpha, beta_p)), 4)
    ci_high = round(float(beta_dist.ppf(0.90, alpha, beta_p)), 4)

    # 4. Structured uncertainty reasons & open-question templates
    reasons: list[UncertaintyReason] = []
    questions: list[str] = []

    for gap in data_gaps:
        s_str = gap.start.strftime("%Y-%m-%d %H:%M")
        e_str = gap.end.strftime("%Y-%m-%d %H:%M")
        reasons.append(
            UncertaintyReason(
                code="DATA_GAP",
                summary=f"Telemetry {gap.metric_id} on {gap.entity_id} missing {s_str} -> {e_str} ({gap.missing_points}h)",
                details={"entity_id": gap.entity_id, "metric_id": gap.metric_id, "start": s_str, "end": e_str},
            )
        )
        questions.append(
            f"Telemetry for {gap.entity_id} {gap.metric_id} is missing {s_str} to {e_str}. "
            f"Backfill from monitoring to confirm or rule out errors (if confirmed ~ {p_opt:.2f}; if normal ~ {p_pess:.2f})."
        )

    late_sigs = [it.signal for it in weighted_items if "LATE_ARRIVAL" in it.signal.flags]
    for lsig in late_sigs:
        delay_d = round((lsig.available_at - lsig.event_time).total_seconds() / 86400.0, 1)
        reasons.append(
            UncertaintyReason(
                code="LATE_ARRIVAL",
                summary=f"{lsig.source_record_id} arrived {delay_d}d after event_time",
                details={"signal_id": lsig.signal_id, "delay_days": delay_d},
            )
        )
        questions.append(
            f"Record {lsig.source_record_id} ({lsig.title}) was reported {delay_d} days late; verify whether other incidents occurred during this window."
        )

    seen_contra_msg: set[str] = set()
    for a_id, b_id, detail in contradiction_pairs:
        msg = f"Conflicting evidence between {a_id} and {b_id}: {detail}"
        if msg in seen_contra_msg:
            continue
        seen_contra_msg.add(msg)
        reasons.append(
            UncertaintyReason(
                code="CONTRADICTION",
                summary=msg,
                details={"a": a_id, "b": b_id, "detail": detail},
            )
        )
        questions.append(
            f"Resolve contradiction ({detail}) between {a_id} and {b_id} (p_opt={p_opt:.2f} vs p_pess={p_pess:.2f})."
        )

    for c in counter_items:
        if c.counter_type in {"VENDOR_OPERATIONAL_NOTICE", "EFFECTIVE_CONTROL_TEST"} and not c.covers_period:
            msg = c.reason
            if msg not in seen_contra_msg:
                seen_contra_msg.add(msg)
                reasons.append(
                    UncertaintyReason(
                        code="CONTRADICTION",
                        summary=msg,
                        details={"signal_id": c.signal_id, "covers_period": c.covers_period},
                    )
                )
                questions.append(f"Confirm coverage or obtain vendor RCA: {c.reason}.")

    for it in weighted_items:
        if "UNRESOLVED_ENTITY" in it.signal.flags:
            reasons.append(
                UncertaintyReason(
                    code="UNRESOLVED_ENTITY",
                    summary=f"Signal {it.signal.source_record_id} references unknown entity",
                    details={"signal_id": it.signal.signal_id},
                )
            )
            questions.append(f"Verify CMDB mapping for unresolved entity on {it.signal.source_record_id}.")

    if n_eff < 4.0 and weighted_items:
        reasons.append(
            UncertaintyReason(
                code="THIN_EVIDENCE",
                summary=f"Effective sample size is low (n_eff={n_eff:.1f})",
                details={"n_eff": round(n_eff, 2)},
            )
        )
    if base_features.n_types <= 1 and weighted_items:
        reasons.append(
            UncertaintyReason(
                code="SINGLE_SOURCE",
                summary="Supporting evidence comes from a single source type",
                details={"n_types": base_features.n_types},
            )
        )

    return UncertaintyResult(
        p_opt=p_opt,
        p_pess=p_pess,
        ci_low=ci_low,
        ci_high=ci_high,
        n_eff=round(n_eff, 3),
        reasons=reasons,
        open_questions=list(dict.fromkeys(questions)),
    )
