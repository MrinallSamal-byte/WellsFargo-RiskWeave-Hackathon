"""Leave-one-out sensitivity analysis (PLAN.md §15.5, AGENTS.md §5)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from riskweave.db.repositories import InsightRepo, SignalRepo
from riskweave.detection.evidence import compute_evidence_weight
from riskweave.detection.features import compute_features
from riskweave.detection.gates import evaluate_gates
from riskweave.detection.scoring import score
from riskweave.detection.state_machine import StateMachineContext, transition_state
from riskweave.graph.reasoning import counter_signals, is_explained_by
from riskweave.graph.store import GraphStore
from riskweave.models.common import HypothesisState
from riskweave.models.graph import LinkInfo
from riskweave.models.insight import Insight, SensitivityItem, SensitivityPayload


def compute_loo_sensitivity(
    *,
    insight: Insight,
    signal_repo: SignalRepo,
    graph: GraphStore,
    rules: dict[str, Any],
    precomputed_weighted: list[Any] | None = None,
    precomputed_counters: list[Any] | None = None,
) -> SensitivityPayload:
    """Recompute p_mid and state removing each top-15 evidence item and each source type."""
    as_of = insight.timing.as_of
    fm_id = insight.failure_mode.id if insight.failure_mode else None
    scope_set = {e.id for e in insight.affected_entities}
    lookback = int(rules.get("windows", {}).get("lookback_days", 21))
    win_start = as_of - timedelta(days=lookback)

    if precomputed_weighted is not None:
        weighted = list(precomputed_weighted)
    else:
        sigs_map = signal_repo.get_many([ev.signal_id for ev in insight.evidence])
        weighted = []
        for ev in insight.evidence:
            sig = sigs_map.get(ev.signal_id)
            if sig is None:
                continue
            _, expl_c, expl_lbl = is_explained_by(graph, sig.signal_id)
            link = LinkInfo(
                confidence=ev.link.confidence,
                explicit=ev.link.explicit,
                semantic=ev.link.semantic,
                graph=ev.link.graph,
                path=ev.link.path,
                matched_terms=ev.link.matched_terms,
                disputed=ev.disputed,
            )
            weighted.append(
                compute_evidence_weight(
                    sig, link, as_of, rules, explained_conf=expl_c, explained_by_label=expl_lbl, hypothesis_id=insight.hypothesis_id
                )
            )

    counters = (
        list(precomputed_counters)
        if precomputed_counters is not None
        else (
            counter_signals(graph, signal_repo, fm_id, scope_set, win_start, as_of)
            if fm_id
            else []
        )
    )
    bias_override = float(rules.get("novel", {}).get("bias", -3.5)) if fm_id is None else None
    base_p = insight.confidence.p_mid
    base_state = insight.state

    by_evidence: list[SensitivityItem] = []
    sorted_w = sorted(weighted, key=lambda x: (-x.weight, x.signal.signal_id))
    for target in sorted_w[:15]:
        subset = [w for w in weighted if w.signal.signal_id != target.signal.signal_id]
        feat = compute_features(
            weighted_items=subset,
            counter_items=counters,
            sim_now=as_of,
            rules=rules,
            fm_id=fm_id,
            scope_entities=scope_set,
            store=graph,
        )
        sc = score(feat.features, rules, fm_id=fm_id, bias_override=bias_override)
        gates = evaluate_gates(feat, rules)
        sm = transition_state(
            StateMachineContext(
                current_state=HypothesisState.NONE,
                p_mid=sc.p_mid,
                p_opt=sc.p_mid,
                p_pess=sc.p_mid,
                gates=gates,
                n_items_w01=feat.n_items_w01,
                n_types=feat.n_types,
                n_contra=feat.n_contra,
            ),
            rules,
        )
        by_evidence.append(
            SensitivityItem(
                key=target.signal.signal_id,
                label=f"{target.signal.source_record_id}: {target.signal.title[:60]}",
                p_without=sc.p_mid,
                delta_p=round(sc.p_mid - base_p, 4),
                state_without=sm.next_state,
            )
        )

    by_source: list[SensitivityItem] = []
    for st in sorted({str(w.signal.source_type) for w in weighted}):
        subset = [w for w in weighted if str(w.signal.source_type) != st]
        feat = compute_features(
            weighted_items=subset,
            counter_items=counters,
            sim_now=as_of,
            rules=rules,
            fm_id=fm_id,
            scope_entities=scope_set,
            store=graph,
        )
        sc = score(feat.features, rules, fm_id=fm_id, bias_override=bias_override)
        gates = evaluate_gates(feat, rules)
        sm = transition_state(
            StateMachineContext(
                current_state=HypothesisState.NONE,
                p_mid=sc.p_mid,
                p_opt=sc.p_mid,
                p_pess=sc.p_mid,
                gates=gates,
                n_items_w01=feat.n_items_w01,
                n_types=feat.n_types,
                n_contra=feat.n_contra,
            ),
            rules,
        )
        by_source.append(
            SensitivityItem(
                key=st,
                label=f"Without {st}",
                p_without=sc.p_mid,
                delta_p=round(sc.p_mid - base_p, 4),
                state_without=sm.next_state,
            )
        )

    fragile = [item for item in by_evidence if item.state_without != base_state]
    if base_state == HypothesisState.EMERGING and not fragile:
        summary = "Robust: the insight remains EMERGING if any single evidence item is removed."
    elif fragile:
        top_dep = min(fragile, key=lambda i: i.delta_p)
        summary = f"Sensitive: depends critically on {top_dep.key} (removal drops p to {top_dep.p_without:.2f}, state {top_dep.state_without})."
    else:
        summary = f"Removing any single evidence item shifts probability by at most {max((abs(i.delta_p) for i in by_evidence), default=0.0):.2f}."

    return SensitivityPayload(
        insight_id=insight.insight_id,
        baseline_p_mid=base_p,
        baseline_state=base_state,
        robustness_summary=summary,
        by_evidence=by_evidence,
        by_source_type=by_source,
    )


def simulate_insight_whatif(
    *,
    insight: Insight,
    signal_repo: SignalRepo,
    graph: GraphStore,
    rules: dict[str, Any],
    exclude_signal_ids: list[str] | tuple[str, ...] = (),
    ignore_counter_evidence: bool = False,
    extra_counter_weight: float = 0.0,
    simulate_ctrl_red: bool = False,
) -> dict[str, Any]:
    """Read-only counterfactual what-if simulation for an Insight without mutating any state (RW-12)."""
    from riskweave.models.graph import CounterInfo

    as_of = insight.timing.as_of
    fm_id = insight.failure_mode.id if insight.failure_mode else None
    scope_set = {e.id for e in insight.affected_entities}
    lookback = int(rules.get("windows", {}).get("lookback_days", 21))
    win_start = as_of - timedelta(days=lookback)

    sigs_map = signal_repo.get_many([ev.signal_id for ev in insight.evidence])
    weighted = []
    for ev in insight.evidence:
        sig = sigs_map.get(ev.signal_id)
        if sig is None:
            continue
        _, expl_c, expl_lbl = is_explained_by(graph, sig.signal_id)
        link = LinkInfo(
            confidence=ev.link.confidence,
            explicit=ev.link.explicit,
            semantic=ev.link.semantic,
            graph=ev.link.graph,
            path=ev.link.path,
            matched_terms=ev.link.matched_terms,
            disputed=ev.disputed,
        )
        weighted.append(
            compute_evidence_weight(
                sig,
                link,
                as_of,
                rules,
                explained_conf=expl_c,
                explained_by_label=expl_lbl,
                hypothesis_id=insight.hypothesis_id,
            )
        )

    exclude_set = set(exclude_signal_ids)
    sub_weighted = [w for w in weighted if w.signal.signal_id not in exclude_set]

    counters: list[CounterInfo] = []
    if not ignore_counter_evidence and fm_id:
        counters = counter_signals(graph, signal_repo, fm_id, scope_set, win_start, as_of)
    if extra_counter_weight > 0.0:
        counters = [
            *counters,
            CounterInfo(
                signal_id="SIM-COUNTER-CTRL",
                counter_type="EFFECTIVE_CONTROL_TEST",
                reason="Simulated effective control verification",
                weight=round(float(extra_counter_weight), 4),
            ),
        ]

    bias_override = float(rules.get("novel", {}).get("bias", -3.5)) if fm_id is None else None
    feat = compute_features(
        weighted_items=sub_weighted,
        counter_items=counters,
        sim_now=as_of,
        rules=rules,
        fm_id=fm_id,
        scope_entities=scope_set,
        store=graph,
    )
    sim_features = dict(feat.features)
    if simulate_ctrl_red:
        sim_features["f_ctrl"] = max(sim_features.get("f_ctrl", 0.0), 0.70)

    sc = score(sim_features, rules, fm_id=fm_id, bias_override=bias_override)
    gates = evaluate_gates(feat, rules)
    sm_raw = transition_state(
        StateMachineContext(
            current_state=HypothesisState.NONE,
            p_mid=sc.p_mid,
            p_opt=sc.p_mid,
            p_pess=sc.p_mid,
            gates=gates,
            n_items_w01=feat.n_items_w01,
            n_types=feat.n_types,
            n_contra=feat.n_contra,
        ),
        rules,
    )
    sm_held = transition_state(
        StateMachineContext(
            current_state=insight.state,
            p_mid=sc.p_mid,
            p_opt=sc.p_mid,
            p_pess=sc.p_mid,
            gates=gates,
            n_items_w01=feat.n_items_w01,
            n_types=feat.n_types,
            n_contra=feat.n_contra,
        ),
        rules,
    )

    base_p = float(insight.confidence.p_mid)
    return {
        "insight_id": insight.insight_id,
        "baseline": {
            "p_mid": round(base_p, 4),
            "state": str(insight.state),
            "gates": dict(insight.gates),
            "evidence_count": len(weighted),
        },
        "simulated": {
            "p_mid": round(sc.p_mid, 4),
            "logit": round(sc.logit, 4),
            "delta_p": round(sc.p_mid - base_p, 4),
            "raw_state": str(sm_raw.next_state),
            "next_state": str(sm_held.next_state),
            "gates": gates.as_dict(),
            "gate_reasons": list(gates.reasons),
            "features": sim_features,
            "contributions": [c.model_dump() for c in sc.contributions],
            "retained_count": len(sub_weighted),
            "excluded_count": len(weighted) - len(sub_weighted),
            "reasons": list(sm_raw.reasons),
        },
    }
