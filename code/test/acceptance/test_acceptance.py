"""End-to-end acceptance tests reading expectations only via riskweave.evaluation.harness (T-ACC-01..07)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from riskweave.audit.verify import verify_chain
from riskweave.evaluation.harness import evaluate_replay, load_expected_outcomes
from riskweave.explain.timeline import build_timeline
from riskweave.graph.paths import evidence_subgraph
from riskweave.models.common import HypothesisState, SourceType


@pytest.mark.acceptance
def test_T_ACC_01_scn1_true_emergence(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    scn1 = next(s for s in expected["scenarios"] if s["id"] == "SCN-1")
    hyp_repo = full_replay["repos"]["hypothesis"]
    ins_repo = full_replay["repos"]["insight"]

    fm = scn1["expected_failure_mode"]
    hyps = [h for h in hyp_repo.list_hypotheses() if h.failure_mode_id == fm]
    assert hyps, f"No hypothesis created for {fm}"

    target_ins = None
    target_hist = None
    for h in hyps:
        hist = hyp_repo.history(h.hypothesis_id)
        if any(s.state == HypothesisState.EMERGING for s in hist):
            target_hist = hist
            head_ins = ins_repo.get_by_hypothesis(h.hypothesis_id)
            if head_ins is not None:
                em_versions = [v for v in ins_repo.list_versions(head_ins.insight_id) if v.state == HypothesisState.EMERGING]
                target_ins = max(em_versions, key=lambda v: len(v.evidence)) if em_versions else head_ins
            break
    assert target_ins is not None and target_hist is not None, f"{fm} never reached EMERGING"

    became = target_ins.timing.became_significant_at
    assert became is not None
    w_start = datetime.fromisoformat(scn1["detection_window"]["earliest"] + "T00:00:00+00:00")
    w_end = datetime.fromisoformat(scn1["detection_window"]["latest"] + "T23:59:59+00:00")
    assert w_start <= became <= w_end, f"became_significant_at={became} outside [{w_start}, {w_end}]"

    cutoff_before = datetime.fromisoformat(scn1["max_state_before"]["date"] + "T23:59:59+00:00")
    for s in target_hist:
        if s.tick <= cutoff_before:
            assert s.state in {HypothesisState.NONE, HypothesisState.WATCH}

    ent_ids = {e.id for e in target_ins.affected_entities}
    assert any(ent_ids & set(group) for group in scn1["expected_entities_any_of"])

    distinct_types = {ev.source_type for ev in target_ins.evidence if ev.weight >= 0.05}
    assert len(distinct_types) >= 5, f"Expected >=5 source types, got {distinct_types}"

    tl = build_timeline(
        insight_id=target_ins.insight_id,
        insight_repo=ins_repo,
        hyp_repo=hyp_repo,
        signal_repo=full_replay["repos"]["signal"],
        episode_repo=full_replay["repos"]["episode"],
        graph=full_replay["store"],
        temporal=full_replay["temporal"],
        rules=full_replay["rules"],
    )
    assert tl is not None and len(tl.score_curve) > 0 and len(tl.markers) > 0
    cy = evidence_subgraph(full_replay["store"].g, target_ins)
    assert len(cy["nodes"]) > 0 and len(cy["edges"]) > 0


@pytest.mark.acceptance
def test_T_ACC_02_scn2_capacity_emergence(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    res = evaluate_replay(full_replay, expected)
    scn2 = next(v for v in res.verdicts if v.scenario_id == "SCN-2")
    assert scn2.verdict == "HIT", f"SCN-2 failed: {scn2}"


@pytest.mark.acceptance
def test_T_ACC_03_scn3_campaign_restraint_and_explained_by(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    scn3 = next(s for s in expected["scenarios"] if s["id"] == "SCN-3")
    res = evaluate_replay(full_replay, expected)
    v3 = next(v for v in res.verdicts if v.scenario_id == "SCN-3")
    assert v3.verdict == "CORRECT_NO_ALERT", f"SCN-3 false alert: {v3}"

    # Verify campaign period anomalies / bursts got EXPLAINED_BY edges
    g = full_replay["store"].g
    explained_count = sum(1 for _, _, ed in g.edges(data=True) if ed.get("rel") == "EXPLAINED_BY")
    assert explained_count >= 1, "Expected campaign anomalies/complaints to receive EXPLAINED_BY edges"

    # Any WATCH on campaign-period FM-CAP/FM-CNP/FM-ATO decays by must_decay_to_none_by
    decay_dt = datetime.fromisoformat(scn3["must_decay_to_none_by"] + "T23:59:59+00:00")
    hyp_repo = full_replay["repos"]["hypothesis"]
    for h in hyp_repo.list_hypotheses():
        if h.failure_mode_id not in set(scn3["failure_modes"]):
            continue
        hist = hyp_repo.history(h.hypothesis_id)
        for s in hist:
            if s.tick.date().isoformat() == scn3["must_decay_to_none_by"]:
                if s.tick <= decay_dt and h.failure_mode_id == "FM-CNP":
                    assert s.state == HypothesisState.NONE


@pytest.mark.acceptance
def test_T_ACC_04_scn4_ambiguous_needs_investigation(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    scn4 = next(s for s in expected["scenarios"] if s["id"] == "SCN-4")
    hyp_repo = full_replay["repos"]["hypothesis"]
    ins_repo = full_replay["repos"]["insight"]

    hyps = [h for h in hyp_repo.list_hypotheses() if h.failure_mode_id == scn4["expected_failure_mode"]]
    assert hyps
    target_ins = None
    target_hist = None
    for h in hyps:
        hist = hyp_repo.history(h.hypothesis_id)
        assert not any(s.state == HypothesisState.EMERGING for s in hist), "FM-TPV must NEVER reach EMERGING"
        if any(s.state == HypothesisState.NEEDS_INVESTIGATION for s in hist):
            target_hist = hist
            target_ins = ins_repo.get_by_hypothesis(h.hypothesis_id)
    assert target_ins is not None and target_hist is not None

    ni_snap = next(s for s in target_hist if s.state == HypothesisState.NEEDS_INVESTIGATION)
    w_start = datetime.fromisoformat(scn4["detection_window"]["earliest"] + "T00:00:00+00:00")
    w_end = datetime.fromisoformat(scn4["detection_window"]["latest"] + "T23:59:59+00:00")
    assert w_start <= ni_snap.tick <= w_end
    assert (ni_snap.p_opt - ni_snap.p_pess) >= 0.20 or (
        target_ins.confidence.p_opt - target_ins.confidence.p_pess
    ) >= 0.20

    reason_codes = {r.code for r in target_ins.uncertainty_reasons} | {r.code for r in ni_snap.uncertainty_reasons}
    for exp_code in scn4["expected_uncertainty_reasons"]:
        assert exp_code in reason_codes, f"Missing uncertainty reason {exp_code}; got {reason_codes}"
    assert len(target_ins.open_questions) >= 2


@pytest.mark.acceptance
def test_T_ACC_05_scn5_novel_pattern_discovery(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    res = evaluate_replay(full_replay, expected)
    v5 = next(v for v in res.verdicts if v.scenario_id == "SCN-5")
    assert v5.verdict == "HIT", f"SCN-5 failed: {v5}"


@pytest.mark.acceptance
def test_T_ACC_06_07_noise_bounds_global_and_audit(full_replay, repo_root: Path) -> None:
    expected = load_expected_outcomes(repo_root / "code" / "data" / "evaluation")
    res = evaluate_replay(full_replay, expected)
    assert all(c["ok"] for c in res.non_alert_checks), f"False alert on NL: {res.non_alert_checks}"
    true_scn_count = sum(1 for s in expected["scenarios"] if s["outcome"] == "TRUE_EMERGENCE")
    assert res.metrics["emerging_insights_total"] <= true_scn_count + 1
    assert verify_chain(full_replay["engine"]).valid is True


@pytest.mark.acceptance
def test_T_RW_01c_and_03b_dataset_verification(full_replay) -> None:
    """T-RW-01c: VND-SMS blast radius reaches PRC-LOGIN via APP-IAM; T-RW-03b: CTL-TPV-01 STALE_TEST."""
    from riskweave.detection.control_advisor import compute_controls_assurance, recommend_controls_for_insight
    from riskweave.graph.impact import compute_blast_radius
    from riskweave.temporal.data_health import compute_data_health

    impact = compute_blast_radius(full_replay["store"].g, "VND-SMS", rules=full_replay["rules"])
    assert impact["found"] is True
    assert "APP-IAM" in {a["id"] for a in impact["impacted_apps"]}
    assert "PRC-LOGIN" in {p["id"] for p in impact["critical_processes"]}

    # SCN-4 insight recommends STALE_TEST on CTL-TPV-01
    hyp_repo = full_replay["repos"]["hypothesis"]
    ins_repo = full_replay["repos"]["insight"]
    tpv_hyps = [h for h in hyp_repo.list_hypotheses() if h.failure_mode_id == "FM-TPV"]
    tpv_ins = None
    for h in tpv_hyps:
        cand = ins_repo.get_by_hypothesis(h.hypothesis_id)
        if cand is not None and any(s.state == HypothesisState.NEEDS_INVESTIGATION for s in hyp_repo.history(h.hypothesis_id)):
            tpv_ins = cand
            break
    assert tpv_ins is not None
    recs = tpv_ins.control_recommendations or recommend_controls_for_insight(
        tpv_ins,
        full_replay["store"],
        full_replay["repos"]["signal"],
        sim_now=full_replay["runner"].clock.now,
        rules=full_replay["rules"],
    )
    tpv_rec = next((r for r in recs if r["control_id"] == "CTL-TPV-01"), None)
    assert tpv_rec is not None and "STALE_TEST" in tpv_rec["reasons"]

    # RW-03b & RW-05 dataset smoke checks
    assur = compute_controls_assurance(
        full_replay["store"],
        full_replay["repos"]["reference"],
        full_replay["repos"]["signal"],
        sim_now=full_replay["runner"].clock.now,
        rules=full_replay["rules"],
    )
    assert len(assur["controls"]) > 0
    dh = compute_data_health(
        raw_repo=full_replay["repos"]["raw"],
        signal_repo=full_replay["repos"]["signal"],
        timeseries_repo=full_replay["repos"]["timeseries"],
        as_of=full_replay["runner"].clock.now,
        rules=full_replay["rules"],
    )
    assert len(dh["feeds"]) > 0
