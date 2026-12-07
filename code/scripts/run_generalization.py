"""How well do the unchanged rules do on datasets they were not built on?

Generates datasets that were never used to build or tune the detector (new seeds, later start dates, more or less
noise, one source removed, every system and control ID renamed, and datasets with no real risk), replays each with the
committed rules, and writes ``artifacts/test-results/generalization.md``. Nothing is tuned to these results.

Usage (from repo root):
    PYTHONPATH=code:code/src python code/scripts/run_generalization.py [--workers 4]

The datasets come from the same generator as version A, so this measures robustness to variation, not performance on
real data.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "code", ROOT / "code" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from datagen.context import MAIN_SCENARIO_OFFSETS, OFFICIAL_DAYS  # noqa: E402
from datagen.generate import generate_dataset  # noqa: E402

SIM_END = (datetime(2026, 9, 1, tzinfo=timezone.utc) + timedelta(days=OFFICIAL_DAYS - 1)).strftime("%Y-%m-%dT23:59:59Z")
RISK_STORIES = ("SCN-1", "SCN-2", "SCN-4", "SCN-5")
SOURCES = (
    "TELEMETRY", "SECURITY_ALERT", "COMPLAINT", "INCIDENT", "DEFECT", "CHANGE",
    "KRI", "CONTROL_TEST", "ISSUE", "ORE", "BUSINESS_EVENT",
)
ID_COLUMNS = (
    ("applications", "app_id", "svc"), ("processes", "process_id", "flow"), ("vendors", "vendor_id", "supplier"),
    ("controls", "control_id", "check"), ("kri_definitions", "kri_id", "gauge"), ("org_units", "org_unit_id", "team"),
)


def variants() -> list[dict[str, Any]]:
    base = dict(MAIN_SCENARIO_OFFSETS)
    out: list[dict[str, Any]] = []
    for seed in (1, 2, 3, 4, 5, 6, 8, 9, 10, 11):
        out.append({"group": "New random seed", "name": f"seed {seed}", "args": {"seed": seed, "scenario_offsets": base}})
    for shift in (7, 14, 21):
        offsets = {story: base.get(story, 0) + shift for story in RISK_STORIES}
        out.append({"group": "Risks start later", "name": f"{shift} days later", "args": {"seed": 42, "scenario_offsets": offsets}})
    for scale in (0.5, 1.5, 2.0):
        out.append({"group": "Different noise level", "name": f"noise x{scale}", "args": {"seed": 42, "scenario_offsets": base, "noise_scale": scale}})
    for source in SOURCES:
        out.append({"group": "One source removed", "name": f"no {source}", "args": {"seed": 42, "scenario_offsets": base, "drop_source": source}})
    out.append({"group": "All IDs renamed", "name": "renamed IDs", "args": {"seed": 42, "scenario_offsets": base}, "rename": True})
    for seed in (1, 2, 3, 4, 5):
        out.append({"group": "No real risk", "name": f"null, seed {seed}", "args": {"seed": seed, "scenario_offsets": base, "scenarios": ["SCN-3"]}})
    return out


def rename_ids(data_dir: Path, eval_dir: Path) -> int:
    """Give every system, process, vendor, control, KRI and team an unrelated ID, in the data and the answer sheet."""
    import csv

    mapping: dict[str, str] = {}
    for file_name, column, prefix in ID_COLUMNS:
        with (data_dir / "reference" / f"{file_name}.csv").open(encoding="utf-8") as fh:
            ids = sorted({row[column] for row in csv.DictReader(fh)})
        # numbered in reverse so that the sorting order changes as well as the names
        mapping.update({old: f"{prefix}_{900 - i}" for i, old in enumerate(ids)})
    pattern = re.compile(
        r"(?<![A-Za-z0-9_-])(" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")(?![A-Za-z0-9_-])"
    )
    for path in [*data_dir.rglob("*.csv"), eval_dir / "expected_outcomes.yaml"]:
        text = path.read_text(encoding="utf-8")
        path.write_text(pattern.sub(lambda m: mapping[m.group(1)], text), encoding="utf-8")
    return len(mapping)


def run_variant(variant: dict[str, Any]) -> dict[str, Any]:
    from riskweave.evaluation import evaluate_replay, load_expected_outcomes
    from riskweave.runtime import build_runtime_services
    from riskweave.settings import Settings

    try:
        with tempfile.TemporaryDirectory() as td:
            data_dir, eval_dir = Path(td) / "synthetic", Path(td) / "evaluation"
            generate_dataset(out_dir=data_dir, eval_out=eval_dir, num_days=OFFICIAL_DAYS, **variant["args"])
            if variant.get("rename"):
                rename_ids(data_dir, eval_dir)
            settings = Settings(
                _env_file=None, DB_PATH=str(Path(td) / "run.db"), DATASET_DIR=str(data_dir),
                CONFIG_DIR=str(ROOT / "code" / "config"), AUTO_RUN_TO="", LLM_PROVIDER="none", SIM_END=SIM_END,
            )
            services = build_runtime_services(settings=settings, do_reset=True)
            services["runner"].run_until(settings.sim_end_dt)
            result = evaluate_replay(services, load_expected_outcomes(eval_dir))
    except Exception as exc:  # noqa: BLE001 - a crash on unseen data is itself a result
        return {"group": variant["group"], "name": variant["name"], "error": f"{type(exc).__name__}: {exc}"}
    return {
        "group": variant["group"],
        "name": variant["name"],
        "passed": result.metrics["scenarios_passed"],
        "total": result.metrics["scenarios_total"],
        "false_alerts": result.metrics["false_alerts"],
        "mean_lead_days": result.metrics["mean_lead_time_days"],
        "novel_raised": result.metrics["novel_patterns_raised"],
        "novel_off_story": result.metrics["novel_patterns_off_story"],
        "verdicts": {v.scenario_id: v.verdict for v in result.verdicts},
        "noise_checks_failed": [c["id"] for c in result.non_alert_checks if not c["ok"]],
    }


def render(rows: list[dict[str, Any]]) -> str:
    ok = [r for r in rows if "error" not in r]
    risk_runs = [r for r in ok if r["group"] != "No real risk"]
    null_runs = [r for r in ok if r["group"] == "No real risk"]
    lines = [
        "# Generalisation test: unchanged rules on unseen datasets",
        "",
        "Generated by `code/scripts/run_generalization.py`. The rules, weights and thresholds are the committed ones, tuned on",
        "version A only. Every dataset here comes from the same synthetic generator, so this shows robustness to variation, not",
        "performance on real data.",
        "",
        f"Runs: {len(rows)}. Runs that crashed: {len(rows) - len(ok)}.",
        "",
        "## By kind of change",
        "",
        "| Change | Runs | Scenarios passed | False alerts | Novel patterns off story |",
        "|---|---:|---:|---:|---:|",
    ]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in ok:
        groups[r["group"]].append(r)
    for name, members in groups.items():
        passed, total = sum(m["passed"] for m in members), sum(m["total"] for m in members)
        lines.append(
            f"| {name} | {len(members)} | {passed} of {total} | {sum(m['false_alerts'] for m in members)} | "
            f"{sum(m['novel_off_story'] for m in members)} |"
        )

    lines += ["", "## By scenario, over the runs that contain a real risk", "", "| Scenario | Passed | Runs | Other results |", "|---|---:|---:|---|"]
    by_scenario: dict[str, list[str]] = defaultdict(list)
    for r in risk_runs:
        for sid, verdict in r["verdicts"].items():
            by_scenario[sid].append(verdict)
    for sid, verdicts in sorted(by_scenario.items()):
        good = [v for v in verdicts if v in {"HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"}]
        other = {v: verdicts.count(v) for v in sorted(set(verdicts) - set(good))}
        lines.append(f"| {sid} | {len(good)} | {len(verdicts)} | {', '.join(f'{k} {n}' for k, n in other.items()) or '-'} |")

    if null_runs:
        lines += [
            "",
            f"**Datasets with no real risk ({len(null_runs)}):** false alerts {sum(r['false_alerts'] for r in null_runs)}; "
            f"novel patterns raised {sum(r['novel_raised'] for r in null_runs)}.",
        ]

    lines += ["", "## Every run", "", "| Change | Run | Passed | False alerts | Mean lead (d) | Not passed | Novel raised (off story) |", "|---|---|---|---:|---:|---|---|"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['group']} | {r['name']} | crashed | - | - | {r['error'][:120]} | - |")
            continue
        missed = ", ".join(f"{s} {v}" for s, v in r["verdicts"].items() if v not in {"HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"})
        if r["noise_checks_failed"]:
            missed = ", ".join(filter(None, [missed, "noise check " + ", ".join(r["noise_checks_failed"])]))
        lead = "-" if r["mean_lead_days"] is None else r["mean_lead_days"]
        lines.append(
            f"| {r['group']} | {r['name']} | {r['passed']}/{r['total']} | {r['false_alerts']} | {lead} | {missed or '-'} | "
            f"{r['novel_raised']} ({r['novel_off_story']}) |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay unseen dataset variants with the committed rules")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "test-results"))
    args = parser.parse_args(argv)

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(run_variant, variants()))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "generalization.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    report = render(rows)
    (out / "generalization.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
