"""The marking itself: every verdict must follow from what was raised, not from fixed text."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from riskweave.evaluation.baselines import incident_count_alerts, judge, run_baselines
from riskweave.evaluation.harness import _count_novel_patterns, _first_story_tick, _planted_share
from riskweave.models.common import HypothesisState, SourceType

TRUE = {
    "id": "S-TRUE", "outcome": "TRUE_EMERGENCE", "expected_failure_mode": "RISK-X",
    "expected_entities_any_of": [["SYS-A"]], "detection_window": {"earliest": "2030-01-10", "latest": "2030-01-15"},
}
AMBIGUOUS = {
    "id": "S-AMB", "outcome": "AMBIGUOUS", "expected_entities_any_of": [["SYS-B"]],
    "detection_window": {"earliest": "2030-01-10", "latest": "2030-01-15"},
}
DECOY = {
    "id": "S-DECOY", "outcome": "NO_EMERGENCE", "expected_entities_any_of": [["SYS-A", "SYS-C"]],
    "evidence_period": ["2030-01-08", "2030-01-20"],
}
NOVEL = {
    "id": "S-NOVEL", "outcome": "NOVEL", "expected_entities_any_of": [["SYS-N"]],
    "detection_window": {"earliest": "2030-01-10", "latest": "2030-01-15"},
}
ALL = [TRUE, AMBIGUOUS, DECOY, NOVEL]


def test_T_EVAL_01_baseline_verdicts_follow_the_alerts() -> None:
    assert judge(TRUE, {("2030-01-12", "SYS-A")}, ALL) == ("HIT", "2030-01-12")
    assert judge(TRUE, {("2030-01-02", "SYS-A"), ("2030-01-12", "SYS-A")}, ALL)[0] == "EARLY"
    assert judge(TRUE, {("2030-01-18", "RISK-X")}, ALL)[0] == "LATE"
    assert judge(TRUE, {("2030-01-12", "SYS-Z")}, ALL) == ("MISS", None)
    assert judge(NOVEL, {("2030-01-11", "SYS-N")}, ALL)[0] == "HIT"
    # a threshold rule cannot say "needs investigation", so alerting on the ambiguous case never passes
    assert judge(AMBIGUOUS, {("2030-01-11", "SYS-B")}, ALL)[0] == "OVERCONFIDENT"
    assert judge(DECOY, {("2030-01-09", "SYS-C")}, ALL)[0] == "FALSE_ALERT"
    # an alert on a real risk during that risk's own window is not held against the decoy
    assert judge(DECOY, {("2030-01-12", "SYS-A")}, ALL)[0] == "CORRECT_NO_ALERT"
    assert judge(DECOY, {("2030-01-09", "SYS-A")}, ALL)[0] == "FALSE_ALERT"


def _write(path: Path, rows: list[dict[str, str]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _dataset(root: Path, incidents: list[dict[str, str]]) -> None:
    _write(root / "reference" / "kri_definitions.csv", [{"kri_id": "K1", "monitors": "RISK-X;SYS-A"}], ["kri_id", "monitors"])
    _write(root / "signals" / "kri_observations.csv", [], ["kri_id", "reported_at", "rag"])
    _write(root / "signals" / "telemetry_hourly.csv", [], ["ts", "app_id", "metric_id", "value"])
    _write(root / "signals" / "incidents.csv", incidents, ["incident_id", "reported_at", "app_ids"])
    _write(root / "signals" / "issues.csv", [], ["issue_id", "reported_at", "app_ids"])


def test_T_EVAL_02_silent_baselines_get_no_verdict_for_free(tmp_path: Path) -> None:
    _dataset(tmp_path, [])
    results = run_baselines(tmp_path, {"scenarios": ALL})
    for result in results:
        assert result["verdicts"] == {"S-TRUE": "MISS", "S-AMB": "MISS", "S-DECOY": "CORRECT_NO_ALERT", "S-NOVEL": "MISS"}
        assert result["passed"] == 1 and result["alerting_system_days"] == 0


def test_T_EVAL_03_new_versions_of_one_incident_count_once(tmp_path: Path) -> None:
    one_incident = [{"incident_id": "I1", "reported_at": f"2030-01-0{d}T09:00:00Z", "app_ids": "SYS-A"} for d in (1, 2, 3)]
    _dataset(tmp_path, one_incident)
    assert incident_count_alerts(tmp_path) == set()
    three = [{"incident_id": f"I{d}", "reported_at": f"2030-01-0{d}T09:00:00Z", "app_ids": "SYS-A"} for d in (1, 2, 3)]
    _dataset(tmp_path, three)
    assert incident_count_alerts(tmp_path) == {("2030-01-03", "SYS-A")}


def _snap(day: int, evidence: list[str], state: HypothesisState = HypothesisState.NOVEL_CANDIDATE) -> SimpleNamespace:
    return SimpleNamespace(tick=datetime(2030, 1, day, tzinfo=timezone.utc), evidence_ids=evidence, state=state)


def _signal(source_type: SourceType, record_id: str = "", app: str = "", metric: str = "", day: int = 12) -> SimpleNamespace:
    return SimpleNamespace(
        source_type=source_type, source_record_id=record_id, entity_refs={"application": [app], "metric": [metric]},
        event_time=datetime(2030, 1, day, tzinfo=timezone.utc), event_end=None,
    )


STORY = {
    **NOVEL,
    "planted_records": ["R1", "R2"],
    "planted_series": [{"series": "SYS-N:errors", "from": "2030-01-10T00:00:00Z", "to": "2030-01-14T23:00:00Z"}],
}
SIGNALS = {
    "planted-1": _signal(SourceType.INCIDENT, "R1"),
    "planted-2": _signal(SourceType.COMPLAINT, "R2"),
    "noise-1": _signal(SourceType.DEFECT, "X1"),
    "noise-2": _signal(SourceType.DEFECT, "X2"),
    "noise-3": _signal(SourceType.CHANGE, "X3"),
    "episode-in": _signal(SourceType.ANOMALY_EPISODE, app="SYS-N", metric="errors", day=12),
    "episode-before": _signal(SourceType.ANOMALY_EPISODE, app="SYS-N", metric="errors", day=2),
    "burst": _signal(SourceType.BURST_EPISODE),
}


def test_T_EVAL_04_a_novel_pattern_must_be_made_of_the_storys_records() -> None:
    # sharing a system is not enough: mostly noise records do not count
    assert _planted_share(["planted-1", "noise-1", "noise-2", "noise-3"], STORY, SIGNALS) == (1, 4)
    # an episode counts only on a planted series during the planted dates; count bursts are left out
    assert _planted_share(["episode-in", "episode-before", "burst"], STORY, SIGNALS) == (1, 2)
    history = [
        _snap(2, ["noise-1", "noise-2", "planted-1"]),
        _snap(11, ["planted-1", "planted-2", "noise-1"]),
    ]
    tick, planted, total = _first_story_tick(history, STORY, SIGNALS)
    assert (tick.day, planted, total) == (11, 2, 3)
    assert _first_story_tick([_snap(11, ["planted-1"], HypothesisState.NONE)], STORY, SIGNALS) is None


def test_T_EVAL_05_every_other_novel_pattern_is_counted() -> None:
    hyps = [SimpleNamespace(hypothesis_id=h, failure_mode_id="NOVEL") for h in ("H1", "H2", "H3")]
    histories = {
        "H1": [_snap(2, ["noise-1", "noise-2"])],
        "H2": [_snap(11, ["planted-1", "planted-2"])],
        "H3": [_snap(12, ["planted-1"], HypothesisState.NONE)],
    }
    assert _count_novel_patterns(hyps, histories, {"scenarios": [STORY]}, SIGNALS) == (2, 1)
    # with no planted novel story, every novel pattern is off-story
    assert _count_novel_patterns(hyps, histories, {"scenarios": [TRUE]}, SIGNALS) == (2, 2)
