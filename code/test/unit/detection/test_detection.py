"""Unit tests for detection weights, features, scoring, uncertainty, gates, state machine, and novel discovery (T-DET-01..10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from riskweave.detection.evidence import compute_evidence_weight
from riskweave.detection.features import FeatureResult, compute_features
from riskweave.detection.gates import evaluate_gates
from riskweave.detection.scoring import score
from riskweave.detection.state_machine import StateMachineContext, transition_state
from riskweave.detection.uncertainty import compute_uncertainty
from riskweave.models.common import HypothesisState, SourceType
from riskweave.models.detection import GateResults
from riskweave.models.graph import CounterInfo, LinkInfo
from riskweave.models.records import Signal
from riskweave.models.temporal import DataGap
from riskweave.settings import load_rules


def _sig(
    sid: str,
    st: SourceType,
    sev: float,
    ev_time: datetime,
    *,
    flags: list[str] | None = None,
    status: str | None = "Open",
    retracted: bool = False,
) -> Signal:
    return Signal(
        signal_id=sid,
        source_type=st,
        source_record_id=sid,
        version=1,
        title=f"Title {sid}",
        description="Desc",
        severity=sev,
        status=status,
        event_time=ev_time,
        available_at=ev_time,
        entity_refs={"application": ["APP-X"]},
        flags=flags or ["src_sys:test"],
        retracted=retracted,
    )


def test_T_DET_01_02_03_05_weights_features_contributions_and_sanity(repo_root: Path) -> None:
    rules, _ = load_rules(repo_root / "code" / "config")
    now = datetime(2026, 10, 5, 0, 0, tzinfo=timezone.utc)

    # T-DET-01: Open issue does not decay (EC-54), retracted -> 0, self-generated -> 0 (EC-56)
    open_iss = _sig("SIG-1", SourceType.ISSUE, 0.75, now - timedelta(days=15), status="Open")
    w_open = compute_evidence_weight(open_iss, LinkInfo(confidence=0.8), now, rules)
    assert w_open.decay_term == 1.0
    assert w_open.weight > 0.4

    retracted_sig = _sig("SIG-2", SourceType.COMPLAINT, 0.5, now, retracted=True)
    assert compute_evidence_weight(retracted_sig, LinkInfo(confidence=0.9), now, rules).weight == 0.0

    self_sig = _sig("SIG-3", SourceType.ISSUE, 0.8, now, flags=["src_sys:riskweave", "origin:HYP-1"])
    assert compute_evidence_weight(self_sig, LinkInfo(confidence=1.0), now, rules, hypothesis_id="HYP-1").weight == 0.0

    # T-DET-03: Contributions sum exactly to logit
    feats = {
        "f_acc": 0.8,
        "f_div": 0.67,
        "f_indep": 0.67,
        "f_pers": 0.8,
        "f_trend": 0.6,
        "f_ctrl": 0.6,
        "f_spread": 0.5,
        "f_impact": 0.3,
        "f_counter": 0.1,
    }
    res = score(feats, rules)
    assert abs(sum(c.contribution for c in res.contributions) - res.logit) < 1e-4

    # T-DET-05: Worked sanity checks from PLAN.md §13.5
    assert res.p_mid > 0.85

    decoy_feats = {
        "f_acc": 0.45,
        "f_div": 0.33,
        "f_indep": 0.33,
        "f_pers": 0.50,
        "f_trend": 0.50,
        "f_ctrl": 0.0,
        "f_spread": 0.50,
        "f_impact": 0.10,
        "f_counter": 0.55,
    }
    decoy_res = score(decoy_feats, rules)
    assert decoy_res.p_mid < 0.25


def test_T_DET_04_gates_block_lone_sev1_acute_event(repo_root: Path) -> None:
    rules, _ = load_rules(repo_root / "code" / "config")
    now = datetime(2026, 10, 5, 0, 0, tzinfo=timezone.utc)
    s1 = _sig("SIG-sev1", SourceType.INCIDENT, 1.0, now)
    w = compute_evidence_weight(s1, LinkInfo(confidence=1.0), now, rules)
    feat = compute_features(weighted_items=[w], counter_items=[], sim_now=now, rules=rules)
    gates = evaluate_gates(feat, rules)
    assert gates.G1 is False
    assert gates.G2 is False
    assert gates.G3 is False
    assert gates.G4 is False
    assert gates.acute_event_note is True


def test_T_DET_06_uncertainty_bounds_ordering_property(repo_root: Path) -> None:
    rules, _ = load_rules(repo_root / "code" / "config")
    now = datetime(2026, 10, 5, 0, 0, tzinfo=timezone.utc)
    rng = np.random.Generator(np.random.PCG64(123))

    for trial in range(25):
        items = []
        for j in range(4):
            fl = ["src_sys:s" + str(j)]
            if rng.random() < 0.3:
                fl.append("UNRESOLVED_ENTITY")
            sig = _sig(f"SIG-{trial}-{j}", SourceType.INCIDENT, float(rng.uniform(0.3, 0.9)), now - timedelta(days=j), flags=fl)
            items.append(compute_evidence_weight(sig, LinkInfo(confidence=float(rng.uniform(0.4, 0.95))), now, rules))
        counters = [
            CounterInfo(signal_id="SIG-c", counter_type="EFFECTIVE_CONTROL_TEST", reason="test", weight=0.6)
        ] if trial % 2 == 0 else []
        gaps = [DataGap(entity_id="APP-X", metric_id="m", start=now - timedelta(days=2), end=now - timedelta(days=1), expected_points=24, missing_points=24)] if trial % 3 == 0 else []

        feat = compute_features(weighted_items=items, counter_items=counters, sim_now=now, rules=rules, data_gaps=gaps)
        sc = score(feat.features, rules)
        unc = compute_uncertainty(
            fm_id="FM-TEST",
            scope_entities={"APP-X"},
            weighted_items=items,
            counter_items=counters,
            base_features=feat,
            p_mid=sc.p_mid,
            sim_now=now,
            rules=rules,
            data_gaps=gaps,
        )
        assert unc.p_pess <= sc.p_mid <= unc.p_opt
        assert unc.ci_low <= unc.ci_high


def test_T_DET_07_state_machine_transitions_hysteresis_mute_reraise(repo_root: Path) -> None:
    rules, _ = load_rules(repo_root / "code" / "config")
    all_pass = GateResults(G1=True, G2=True, G3=True, G4=True, G5=True, G6=True)

    # NONE -> WATCH
    out1 = transition_state(
        StateMachineContext(HypothesisState.NONE, p_mid=0.45, p_opt=0.50, p_pess=0.40, gates=all_pass, n_items_w01=2, n_types=2, n_contra=0),
        rules,
    )
    assert out1.next_state == HypothesisState.WATCH

    # WATCH -> EMERGING
    out2 = transition_state(
        StateMachineContext(HypothesisState.WATCH, p_mid=0.80, p_opt=0.85, p_pess=0.75, gates=all_pass, n_items_w01=5, n_types=4, n_contra=0),
        rules,
    )
    assert out2.next_state == HypothesisState.EMERGING

    # Hysteresis: temporary recovery (1 tick below 0.50) holds EMERGING
    out3 = transition_state(
        StateMachineContext(HypothesisState.EMERGING, p_mid=0.42, p_opt=0.48, p_pess=0.38, gates=all_pass, n_items_w01=4, n_types=3, n_contra=0, below_downgrade_streak=0),
        rules,
    )
    assert out3.next_state == HypothesisState.EMERGING
    assert out3.below_downgrade_streak == 1

    # 3rd tick below 0.50 -> RESOLVING
    out4 = transition_state(
        StateMachineContext(HypothesisState.EMERGING, p_mid=0.42, p_opt=0.48, p_pess=0.38, gates=all_pass, n_items_w01=4, n_types=3, n_contra=0, below_downgrade_streak=2),
        rules,
    )
    assert out4.next_state == HypothesisState.RESOLVING

    # NEEDS_INVESTIGATION when p_opt >= 0.70 and p_pess < 0.70
    out_ni = transition_state(
        StateMachineContext(HypothesisState.WATCH, p_mid=0.60, p_opt=0.78, p_pess=0.35, gates=all_pass, n_items_w01=3, n_types=2, n_contra=1),
        rules,
    )
    assert out_ni.next_state == HypothesisState.NEEDS_INVESTIGATION

    # Dismissed mute stays muted until delta_p >= 0.15 AND >= 2 new evidence items
    out_muted = transition_state(
        StateMachineContext(HypothesisState.EMERGING, p_mid=0.85, p_opt=0.9, p_pess=0.8, gates=all_pass, n_items_w01=6, n_types=4, n_contra=0, dismissed=True, muted_p_mid=0.75, new_evidence_since_dismiss=1),
        rules,
    )
    assert out_muted.unmuted_reraise is False

    out_reraise = transition_state(
        StateMachineContext(HypothesisState.EMERGING, p_mid=0.92, p_opt=0.95, p_pess=0.88, gates=all_pass, n_items_w01=8, n_types=4, n_contra=0, dismissed=True, muted_p_mid=0.75, new_evidence_since_dismiss=2),
        rules,
    )
    assert out_reraise.unmuted_reraise is True
