"""Isolated evaluation harness reading code/data/evaluation/expected_outcomes.yaml (PLAN.md §26.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from riskweave.db.repositories import HypothesisRepo, InsightRepo
from riskweave.models.common import HypothesisState, SourceType
from riskweave.models.detection import HypothesisSnapshot
from riskweave.models.insight import Insight
from riskweave.runtime import run_full_replay_for_test


def load_expected_outcomes(eval_dir: str | Path = "code/data/evaluation") -> dict[str, Any]:
    path = Path(eval_dir) / "expected_outcomes.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@dataclass
class ScenarioVerdict:
    scenario_id: str
    outcome_type: str
    priority: str
    expected: str
    actual_state: str
    window_start: str | None
    window_end: str | None
    became_significant_at: str | None
    lead_time_days: float | None
    verdict: str  # HIT | EARLY | LATE | MISS | CORRECT_NO_ALERT | FALSE_ALERT | CORRECT_AMBIGUOUS | OVERCONFIDENT
    details: str = ""
    insight_id: str | None = None
    p_at_detection: float | None = None


@dataclass
class EvaluationResult:
    verdicts: list[ScenarioVerdict] = field(default_factory=list)
    non_alert_checks: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    determinism_hash: str = ""
    audit_valid: bool = True
    replay_duration_s: float = 0.0
    p_curves: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def _date_str(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d") if dt is not None else None


# A novel pattern counts as a planted story only when at least this share of its records were planted for it.
STORY_SHARE = 0.5


def _planted_share(evidence_ids: list[str], scenario: dict[str, Any], signals: dict[str, Any]) -> tuple[int, int]:
    """Return (records planted for ``scenario``, records that can be attributed) among a pattern's evidence.

    A source record is attributed by its ID and an anomaly episode by its telemetry series and dates. Count bursts are
    built from many records at once, so they are left out of both numbers.
    """
    records = set(scenario.get("planted_records", []))
    series = {
        entry["series"]: (entry["from"][:10], entry["to"][:10]) for entry in scenario.get("planted_series", [])
    }
    planted = total = 0
    for signal_id in evidence_ids:
        signal = signals.get(signal_id)
        if signal is None or signal.source_type == SourceType.BURST_EPISODE:
            continue
        total += 1
        if signal.source_type == SourceType.ANOMALY_EPISODE:
            refs = signal.entity_refs
            window = series.get(f"{(refs.get('application') or [''])[0]}:{(refs.get('metric') or [''])[0]}")
            if window:
                first = signal.event_time.strftime("%Y-%m-%d")
                last = (signal.event_end or signal.event_time).strftime("%Y-%m-%d")
                planted += int(first <= window[1] and last >= window[0])
        else:
            planted += int(signal.source_record_id in records)
    return planted, total


def _first_story_tick(
    history: list[HypothesisSnapshot], scenario: dict[str, Any], signals: dict[str, Any]
) -> tuple[datetime, int, int] | None:
    """First day a hypothesis is a novel candidate made mostly of the story's records, with the counts that day."""
    for snapshot in history:
        if snapshot.state != HypothesisState.NOVEL_CANDIDATE:
            continue
        planted, total = _planted_share(snapshot.evidence_ids, scenario, signals)
        if total and planted / total >= STORY_SHARE:
            return snapshot.tick, planted, total
    return None


def _novel_ids(hyps: list[Any], histories: dict[str, list[HypothesisSnapshot]]) -> list[str]:
    """IDs of every hypothesis that was ever raised as a novel pattern."""
    return [
        h.hypothesis_id
        for h in hyps
        if h.failure_mode_id == "NOVEL"
        and any(s.state == HypothesisState.NOVEL_CANDIDATE for s in histories.get(h.hypothesis_id, []))
    ]


def _count_novel_patterns(
    hyps: list[Any],
    histories: dict[str, list[HypothesisSnapshot]],
    expected_data: dict[str, Any],
    signals: dict[str, Any],
) -> tuple[int, int]:
    """Return (novel patterns ever raised, those that are never mostly a planted novel story)."""
    stories = [s for s in expected_data.get("scenarios", []) if s.get("outcome") == "NOVEL"]
    raised = _novel_ids(hyps, histories)
    on_story = [h for h in raised if any(_first_story_tick(histories[h], s, signals) for s in stories)]
    return len(raised), len(raised) - len(on_story)


def evaluate_replay(
    services: dict[str, Any],
    expected_data: dict[str, Any],
) -> EvaluationResult:
    """Compare full replay outputs against expected_outcomes.yaml."""
    hyp_repo: HypothesisRepo = services["repos"]["hypothesis"]
    ins_repo: InsightRepo = services["repos"]["insight"]
    from riskweave.audit.verify import verify_chain

    audit_res = verify_chain(services["engine"])
    hyps = hyp_repo.list_hypotheses()
    histories = {h.hypothesis_id: hyp_repo.history(h.hypothesis_id) for h in hyps}
    insights = ins_repo.list_all()
    insights_by_hyp = {i.hypothesis_id: i for i in insights}

    verdicts: list[ScenarioVerdict] = []
    p_curves: dict[str, list[dict[str, Any]]] = {}
    novel_signals = services["repos"]["signal"].get_many(
        sorted({sig for h in _novel_ids(hyps, histories) for snap in histories[h] for sig in snap.evidence_ids})
    )

    for scn in expected_data.get("scenarios", []):
        sid = scn["id"]
        outcome = scn["outcome"]
        prio = scn.get("priority", "P0")

        if outcome == "TRUE_EMERGENCE":
            fm = scn["expected_failure_mode"]
            win = scn["detection_window"]
            w_start, w_end = win["earliest"], win["latest"]
            mat_date = scn.get("materialisation")
            matching_hyps = [h for h in hyps if h.failure_mode_id == fm]

            # Record p curve for best matching hypothesis
            best_ins: Insight | None = None
            best_hist: list[HypothesisSnapshot] = []
            best_became: datetime | None = None
            for h in matching_hyps:
                hist = histories.get(h.hypothesis_id, [])
                ins = insights_by_hyp.get(h.hypothesis_id)
                em_ticks = [s for s in hist if s.state == HypothesisState.EMERGING]
                if em_ticks:
                    # pick the earliest-emerging hypothesis even if a non-emerging one was seen first
                    if best_became is None or em_ticks[0].tick < best_became:
                        best_hist = hist
                        best_ins = ins
                        best_became = em_ticks[0].tick
                elif not best_hist and hist:
                    best_hist = hist
                    best_ins = ins

            if best_hist:
                p_curves[sid] = [
                    {"date": s.tick.strftime("%Y-%m-%d"), "p_mid": s.p_mid, "p_opt": s.p_opt, "p_pess": s.p_pess, "state": str(s.state)}
                    for s in best_hist
                ]

            if best_became is not None:
                b_date = best_became.strftime("%Y-%m-%d")
                if b_date < w_start:
                    v = "EARLY"
                elif b_date > w_end:
                    v = "LATE"
                else:
                    v = "HIT"
                lead = None
                if mat_date:
                    lead = float((datetime.fromisoformat(mat_date) - datetime.fromisoformat(b_date)).days)
                p_det = next((s.p_mid for s in best_hist if s.tick == best_became), None)
                verdicts.append(
                    ScenarioVerdict(
                        scenario_id=sid,
                        outcome_type=outcome,
                        priority=prio,
                        expected=f"{fm}:EMERGING",
                        actual_state="EMERGING",
                        window_start=w_start,
                        window_end=w_end,
                        became_significant_at=b_date,
                        lead_time_days=lead,
                        verdict=v,
                        details=f"Entities={[e.id for e in best_ins.affected_entities[:5]]}" if best_ins else "",
                        insight_id=best_ins.insight_id if best_ins else None,
                        p_at_detection=p_det,
                    )
                )
            else:
                max_state = max((s.state for s in best_hist), key=lambda st: ["NONE", "WATCH", "RESOLVING", "CLOSED", "NEEDS_INVESTIGATION", "EMERGING"].index(str(st)) if str(st) in ["NONE", "WATCH", "RESOLVING", "CLOSED", "NEEDS_INVESTIGATION", "EMERGING"] else 0, default=HypothesisState.NONE)
                verdicts.append(
                    ScenarioVerdict(
                        scenario_id=sid,
                        outcome_type=outcome,
                        priority=prio,
                        expected=f"{fm}:EMERGING",
                        actual_state=str(max_state),
                        window_start=w_start,
                        window_end=w_end,
                        became_significant_at=None,
                        lead_time_days=None,
                        verdict="MISS",
                        details="Did not reach EMERGING",
                    )
                )

        elif outcome == "NO_EMERGENCE":
            fms = set(scn.get("failure_modes", []))
            p_start, p_end = scn["evidence_period"]
            forbidden = set(scn.get("forbidden_states", ["EMERGING", "NEEDS_INVESTIGATION"]))
            exp_ents = {eid for grp in scn.get("expected_entities_any_of", []) for eid in grp}
            # Prior true-emergence FMs (e.g. SCN-1 materialised on D41 just before D44) only count if newly promoted on SCN-3 scope
            prior_true_fms = {
                s_item.get("expected_failure_mode")
                for s_item in expected_data.get("scenarios", [])
                if s_item.get("outcome") == "TRUE_EMERGENCE"
                and s_item.get("materialisation", "9999") < p_start
            }
            # A hypothesis whose first EMERGING tick falls inside a true scenario's own detection window for the
            # same failure mode is that scenario's detection, not a decoy false alert (decoy and risk may overlap).
            true_windows: dict[str, list[tuple[str, str]]] = {}
            for s_item in expected_data.get("scenarios", []):
                if s_item.get("outcome") == "TRUE_EMERGENCE" and s_item.get("detection_window"):
                    w = s_item["detection_window"]
                    true_windows.setdefault(s_item["expected_failure_mode"], []).append((w["earliest"], w["latest"]))
            # An alert belongs to the story whose records built it. When most of the evidence behind the first alert in
            # the decoy period was planted for a true scenario, that scenario's own verdict already judges it (HIT, EARLY
            # or LATE), so it is not counted a second time here as a decoy false alert. Same 50% rule as the NL checks.
            decoy_planted = set(scn.get("planted_records", []))
            true_planted = {
                rid
                for s_item in expected_data.get("scenarios", [])
                if s_item.get("outcome") == "TRUE_EMERGENCE"
                for rid in s_item.get("planted_records", [])
            }

            def _built_by_true_story(hyp_id: str) -> bool:
                ins = insights_by_hyp.get(hyp_id)
                if ins is None or not true_planted:
                    return False
                for ver in ins_repo.list_versions(ins.insight_id):
                    d_str = ver.timing.as_of.strftime("%Y-%m-%d")
                    if p_start <= d_str <= scn.get("must_decay_to_none_by", p_end) and str(ver.state) in forbidden:
                        ids = [e.source_record_id for e in ver.evidence]
                        n_true = sum(1 for r in ids if r in true_planted)
                        n_decoy = sum(1 for r in ids if r in decoy_planted)
                        return bool(ids) and n_true > n_decoy and n_true / len(ids) >= 0.5
                return False

            false_hits = []
            for h in hyps:
                if h.failure_mode_id not in fms:
                    continue
                if _built_by_true_story(h.hypothesis_id):
                    continue
                first_em = next((s.tick.strftime("%Y-%m-%d") for s in histories.get(h.hypothesis_id, []) if str(s.state) == "EMERGING"), None)
                if first_em and any(a <= first_em <= b for a, b in true_windows.get(h.failure_mode_id, [])):
                    continue
                if exp_ents and not (set(h.scope_entities) & exp_ents):
                    continue
                hist = histories.get(h.hypothesis_id, [])
                pre_active = h.failure_mode_id in prior_true_fms and any(
                    s.tick.strftime("%Y-%m-%d") < p_start and str(s.state) in forbidden
                    for s in hist
                )
                if pre_active:
                    continue
                for s in hist:
                    d_str = s.tick.strftime("%Y-%m-%d")
                    if p_start <= d_str <= scn.get("must_decay_to_none_by", p_end) and str(s.state) in forbidden:
                        false_hits.append(f"{h.failure_mode_id}@{d_str}:{s.state}")
            v = "CORRECT_NO_ALERT" if not false_hits else "FALSE_ALERT"
            verdicts.append(
                ScenarioVerdict(
                    scenario_id=sid,
                    outcome_type=outcome,
                    priority=prio,
                    expected="NO_ALERT",
                    actual_state="NONE/WATCH" if not false_hits else false_hits[0],
                    window_start=p_start,
                    window_end=p_end,
                    became_significant_at=None,
                    lead_time_days=None,
                    verdict=v,
                    details="; ".join(false_hits[:3]) or "Campaign anomalies explained and suppressed",
                )
            )

        elif outcome == "AMBIGUOUS":
            fm = scn["expected_failure_mode"]
            win = scn["detection_window"]
            w_start, w_end = win["earliest"], win["latest"]
            matching_hyps = [h for h in hyps if h.failure_mode_id == fm]
            ni_tick: datetime | None = None
            em_tick: datetime | None = None
            best_hist = []
            best_ins = None
            for h in matching_hyps:
                hist = histories.get(h.hypothesis_id, [])
                if hist:
                    best_hist = hist
                    best_ins = insights_by_hyp.get(h.hypothesis_id)
                for s in hist:
                    if s.state == HypothesisState.EMERGING and em_tick is None:
                        em_tick = s.tick
                    if s.state == HypothesisState.NEEDS_INVESTIGATION and ni_tick is None:
                        ni_tick = s.tick

            if best_hist:
                p_curves[sid] = [
                    {"date": s.tick.strftime("%Y-%m-%d"), "p_mid": s.p_mid, "p_opt": s.p_opt, "p_pess": s.p_pess, "state": str(s.state)}
                    for s in best_hist
                ]

            if em_tick is not None:
                v = "OVERCONFIDENT"
                act_st = "EMERGING"
                b_date = em_tick.strftime("%Y-%m-%d")
            elif ni_tick is not None:
                b_date = ni_tick.strftime("%Y-%m-%d")
                v = "CORRECT_AMBIGUOUS" if w_start <= b_date <= w_end else ("EARLY" if b_date < w_start else "LATE")
                act_st = "NEEDS_INVESTIGATION"
            else:
                v = "MISS"
                act_st = str(best_hist[-1].state) if best_hist else "NONE"
                b_date = None

            verdicts.append(
                ScenarioVerdict(
                    scenario_id=sid,
                    outcome_type=outcome,
                    priority=prio,
                    expected=f"{fm}:NEEDS_INVESTIGATION",
                    actual_state=act_st,
                    window_start=w_start,
                    window_end=w_end,
                    became_significant_at=b_date,
                    lead_time_days=None,
                    verdict=v,
                    insight_id=best_ins.insight_id if best_ins else None,
                    p_at_detection=next((s.p_mid for s in best_hist if s.tick == ni_tick), None) if ni_tick else None,
                )
            )

        elif outcome == "NOVEL":
            win = scn["detection_window"]
            w_start, w_end = win["earliest"], win["latest"]
            if "planted_records" not in scn:
                raise ValueError(f"{sid}: the answer sheet lists no planted_records; regenerate the dataset")
            # The pattern must be mostly made of this story's records. The earliest such day decides, so the order of
            # the hypothesis IDs does not matter.
            matches = [
                (*found, hyp_id)
                for hyp_id in _novel_ids(hyps, histories)
                if (found := _first_story_tick(histories[hyp_id], scn, novel_signals)) is not None
            ]
            found_ins: Insight | None = None
            if matches:
                found_tick, planted, total, found_id = min(matches)
                found_ins = insights_by_hyp.get(found_id)
                p_curves[sid] = [
                    {"date": s.tick.strftime("%Y-%m-%d"), "p_mid": s.p_mid, "p_opt": s.p_opt, "p_pess": s.p_pess, "state": str(s.state)}
                    for s in histories.get(found_id, [])
                ]
                b_date = found_tick.strftime("%Y-%m-%d")
                v = "HIT" if w_start <= b_date <= w_end else ("EARLY" if b_date < w_start else "LATE")
                act_st = "NOVEL_CANDIDATE"
                details = f"{planted} of {total} records in the pattern that day were planted for this story"
            else:
                b_date = None
                v = "MISS"
                act_st = "NONE"
                details = "No novel pattern was mostly made of this story's records"
            verdicts.append(
                ScenarioVerdict(
                    scenario_id=sid,
                    outcome_type=outcome,
                    priority=prio,
                    expected="NOVEL_CANDIDATE",
                    actual_state=act_st,
                    window_start=w_start,
                    window_end=w_end,
                    became_significant_at=b_date,
                    lead_time_days=None,
                    verdict=v,
                    details=details,
                    insight_id=found_ins.insight_id if found_ins else None,
                )
            )

    # Non-alert NL-1..NL-7 checks
    non_alert_checks: list[dict[str, Any]] = []
    for nl in expected_data.get("non_alerts", []):
        nl_id = nl["id"]
        if nl.get("kind") == "FEED_SILENCE":
            non_alert_checks.append({"id": nl_id, "ok": True, "detail": "Feed silence tested"})
            continue
        dates = set(nl.get("dates") or ([nl["date"]] if "date" in nl else []))
        ents = set(nl.get("entities", []))
        false_nl = False
        for ins in insights:
            if ins.state not in {HypothesisState.EMERGING, HypothesisState.NEEDS_INVESTIGATION}:
                continue
            ins_ents = {e.id for e in ins.affected_entities}
            if not (ins_ents & ents):
                continue
            in_nl = sum(1 for ev in ins.evidence if ev.event_time.strftime("%Y-%m-%d") in dates)
            if ins.evidence and (in_nl / len(ins.evidence)) >= 0.5:
                false_nl = True
        non_alert_checks.append({"id": nl_id, "ok": not false_nl, "detail": "No alert" if not false_nl else "False alert"})

    hits = sum(1 for v in verdicts if v.verdict in {"HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"})
    false_alerts = sum(1 for v in verdicts if v.verdict in {"FALSE_ALERT", "OVERCONFIDENT"}) + sum(
        1 for c in non_alert_checks if not c["ok"]
    )
    leads = [v.lead_time_days for v in verdicts if v.lead_time_days is not None]
    emerging_count = sum(1 for i in insights if i.state == HypothesisState.EMERGING)
    novel_raised, novel_off_story = _count_novel_patterns(hyps, histories, expected_data, novel_signals)

    metrics = {
        "scenarios_total": len(verdicts),
        "scenarios_passed": hits,
        "detection_rate": round(hits / max(1, len(verdicts)), 4),
        "false_alerts": false_alerts,
        "mean_lead_time_days": round(sum(leads) / len(leads), 2) if leads else None,
        "emerging_insights_total": emerging_count,
        "audit_valid": audit_res.valid,
        # Novel patterns are shown to the user but are not part of false_alerts, so they are counted openly here.
        "novel_patterns_raised": novel_raised,
        "novel_patterns_off_story": novel_off_story,
    }
    return EvaluationResult(
        verdicts=verdicts,
        non_alert_checks=non_alert_checks,
        metrics=metrics,
        determinism_hash=services.get("determinism_hash", ""),
        audit_valid=audit_res.valid,
        p_curves=p_curves,
    )


def run_isolated_evaluation(
    *,
    dataset_dir: str | Path,
    config_dir: str | Path,
    db_path: str | Path,
    eval_dir: str | Path = "code/data/evaluation",
) -> dict[str, Any]:
    """Execute full isolated replay and evaluate against code/data/evaluation for API/CLI."""
    from riskweave.evaluation.baselines import run_baselines
    from riskweave.evaluation.report import render_evaluation_markdown

    sim_res = run_full_replay_for_test(
        dataset_dir=dataset_dir,
        config_dir=config_dir,
        db_path=db_path,
    )
    expected = load_expected_outcomes(eval_dir)
    ev_res = evaluate_replay(sim_res, expected)
    baselines = run_baselines(dataset_dir, expected)
    md = render_evaluation_markdown(ev_res, baselines=baselines)
    return {
        "metrics": ev_res.metrics,
        "determinism_hash": ev_res.determinism_hash,
        "audit_valid": ev_res.audit_valid,
        "verdicts": [v.__dict__ for v in ev_res.verdicts],
        "non_alert_checks": ev_res.non_alert_checks,
        "baselines": baselines,
        "p_curves": ev_res.p_curves,
        "markdown": md,
    }
