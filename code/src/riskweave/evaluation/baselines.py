"""Simple baselines B1–B3 to prove temporal + KG reasoning beats naive thresholds (PLAN.md §26.6).

Each baseline is a single threshold rule. It produces alerts: the day an alert becomes visible and the item it points
at. Every verdict is computed from those alerts, using the same answer sheet that marks RiskWeave:

* An alert belongs to a scenario when the item it points at is one of the scenario's expected systems or failure modes.
* True and novel emergence: the first such alert inside the detection window is a ``HIT``; before it is ``EARLY``,
  after it is ``LATE``, and no alert is a ``MISS``.
* Ambiguous emergence: a threshold rule cannot say "needs investigation", so an alert inside the window is
  ``OVERCONFIDENT``; otherwise ``EARLY``, ``LATE`` or ``MISS`` as above.
* No emergence: any such alert during the decoy period is a ``FALSE_ALERT``, except one that points at a real risk
  during that risk's own detection window.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

Alert = tuple[str, str]  # (day as YYYY-MM-DD, item the alert points at)

PASSING_VERDICTS = frozenset({"HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"})
_Z_LIMIT = 3.0
_Z_BASELINE_DAYS = 14
_Z_MIN_POINTS = 48
_COUNT_DAYS = 7
_COUNT_LIMIT = 3


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def red_kri_alerts(dataset_dir: Path) -> set[Alert]:
    """B1: every red KRI reading alerts on whatever that KRI monitors."""
    monitors = {
        r["kri_id"]: [m for m in r["monitors"].split(";") if m]
        for r in _rows(dataset_dir / "reference" / "kri_definitions.csv")
    }
    return {
        (r["reported_at"][:10], item)
        for r in _rows(dataset_dir / "signals" / "kri_observations.csv")
        if r["rag"] == "Red"
        for item in monitors.get(r["kri_id"], [])
    }


def telemetry_z_alerts(dataset_dir: Path, first_day: str | None = None) -> set[Alert]:
    """B2: any hourly reading more than three standard deviations from the first two weeks alerts on its system."""
    series: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for r in _rows(dataset_dir / "signals" / "telemetry_hourly.csv"):
        if r["value"]:
            series[(r["app_id"], r["metric_id"])].append((r["ts"][:10], float(r["value"])))

    start = first_day or min((d for points in series.values() for d, _ in points), default="")
    if not start:
        return set()
    baseline_end = (date.fromisoformat(start) + timedelta(days=_Z_BASELINE_DAYS - 1)).isoformat()

    alerts: set[Alert] = set()
    for (app_id, _metric), points in series.items():
        base = [v for d, v in points if d <= baseline_end]
        if len(base) < _Z_MIN_POINTS:
            continue
        mean, sd = float(np.mean(base)), max(float(np.std(base)), 1e-3)
        alerts.update((d, app_id) for d, v in points if abs((v - mean) / sd) > _Z_LIMIT)
    return alerts


def incident_count_alerts(dataset_dir: Path) -> set[Alert]:
    """B3: three or more incidents and issues on one system within seven days. Each record counts once."""
    first_report: dict[tuple[str, str, str], datetime] = {}
    for file_name, id_column in (("incidents.csv", "incident_id"), ("issues.csv", "issue_id")):
        for r in _rows(dataset_dir / "signals" / file_name):
            reported = datetime.fromisoformat(r["reported_at"].replace("Z", "+00:00"))
            for app_id in filter(None, r["app_ids"].split(";")):
                key = (file_name, r[id_column], app_id)
                first_report[key] = min(reported, first_report.get(key, reported))

    by_app: dict[str, list[datetime]] = defaultdict(list)
    for (_file, _record, app_id), reported in first_report.items():
        by_app[app_id].append(reported)

    alerts: set[Alert] = set()
    for app_id, times in by_app.items():
        times.sort()
        for moment in times:
            if sum(1 for t in times if moment - timedelta(days=_COUNT_DAYS) <= t <= moment) >= _COUNT_LIMIT:
                alerts.add((moment.date().isoformat(), app_id))
    return alerts


def scenario_items(scenario: dict[str, Any]) -> set[str]:
    """The systems and failure modes the answer sheet ties to a scenario."""
    items = {item for group in scenario.get("expected_entities_any_of", []) for item in group}
    items.update(scenario.get("failure_modes", []))
    if scenario.get("expected_failure_mode"):
        items.add(scenario["expected_failure_mode"])
    return items


def judge(scenario: dict[str, Any], alerts: set[Alert], all_scenarios: list[dict[str, Any]]) -> tuple[str, str | None]:
    """Return (verdict, day of the deciding alert) for one scenario from a baseline's alerts."""
    items = scenario_items(scenario)
    relevant = sorted((day, item) for day, item in alerts if item in items)

    if scenario["outcome"] == "NO_EMERGENCE":
        start, end = scenario["evidence_period"]
        real = [
            (s["detection_window"]["earliest"], s["detection_window"]["latest"], scenario_items(s))
            for s in all_scenarios
            if s["outcome"] == "TRUE_EMERGENCE"
        ]
        for day, item in relevant:
            if start <= day <= end and not any(a <= day <= b and item in found for a, b, found in real):
                return "FALSE_ALERT", day
        return "CORRECT_NO_ALERT", None

    start = scenario["detection_window"]["earliest"]
    end = scenario["detection_window"]["latest"]
    if not relevant:
        return "MISS", None
    first = relevant[0][0]
    if first < start:
        return "EARLY", first
    if first > end:
        return "LATE", first
    return ("OVERCONFIDENT" if scenario["outcome"] == "AMBIGUOUS" else "HIT"), first


def run_baselines(dataset_dir: str | Path, expected_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Run B1 (any KRI red), B2 (any metric |z|>3) and B3 (7-day incident+issue count >= 3) and mark each scenario."""
    root = Path(dataset_dir)
    first_day = str(expected_data.get("timeline", {}).get("day1") or "")[:10] or None
    rules = (
        ("B1: Any KRI Red", red_kri_alerts(root)),
        ("B2: Any Telemetry |z| > 3", telemetry_z_alerts(root, first_day)),
        ("B3: 7d Incidents+Issues >= 3", incident_count_alerts(root)),
    )
    scenarios = expected_data.get("scenarios", [])
    results: list[dict[str, Any]] = []
    for name, alerts in rules:
        marks = {s["id"]: judge(s, alerts, scenarios) for s in scenarios}
        results.append(
            {
                "baseline": name,
                "verdicts": {sid: verdict for sid, (verdict, _day) in marks.items()},
                "deciding_alert": {sid: day for sid, (_verdict, day) in marks.items()},
                "passed": sum(1 for verdict, _day in marks.values() if verdict in PASSING_VERDICTS),
                "alerting_system_days": len(alerts),
            }
        )
    return results
