"""Does the detector survive the way real feeds actually arrive?

Takes the committed version A data and damages or re-shapes it the way production feeds do (rows out of order,
everything delivered twice, Excel byte-order marks, extra columns, other ISO-8601 spellings, a different calendar
year, corrupt rows, lost rows, late rows, more background volume), replays each with the committed rules, and writes
``artifacts/test-results/stress.md``. Nothing is tuned to these results.

Usage (from repo root):
    PYTHONPATH=code:code/src python code/scripts/run_stress.py [--workers 4]
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "code", ROOT / "code" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

DATA = ROOT / "code" / "data" / "synthetic"
EVAL = ROOT / "code" / "data" / "evaluation"
DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
SHIFT_DAYS = 364  # 52 whole weeks, so weekdays stay where they were
ID_COLUMN = {
    "business_events": "event_id", "change_events": "change_id", "control_tests": "test_id",
    "customer_complaints": "complaint_id", "defects": "defect_id", "incidents": "incident_id", "issues": "issue_id",
    "kri_observations": "obs_id", "operational_risk_events": "ore_id", "security_alerts": "alert_id",
}

# name -> (what it imitates, whether the decisions must be identical to the clean run)
VARIANTS: dict[str, tuple[str, bool]] = {
    "clean": ("The committed data, unchanged", True),
    "shuffled": ("Rows arrive in any order", True),
    "twice": ("Every record is delivered twice", True),
    "excel": ("Files saved by Excel: byte-order mark and Windows line endings", True),
    "extra_column": ("The source system adds a column nobody mapped", True),
    "iso_spellings": ("Timestamps use different valid ISO-8601 spellings", True),
    "next_year": ("The same events 52 weeks later", False),
    "corrupt_rows": ("2% extra rows that are broken", False),
    "lost_10pct": ("10% of records never arrive", False),
    "late_10pct": ("10% of records arrive 3 days late", False),
    "noise_3x": ("Three times the background alerts and complaints", False),
}


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _write(path: Path, header: list[str], rows: list[dict[str, str]], *, excel: bool = False) -> None:
    with path.open("w", encoding="utf-8-sig" if excel else "utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\r\n" if excel else "\n")
        writer.writeheader()
        writer.writerows(rows)


def _shift(text: str) -> str:
    return DATE_RE.sub(lambda m: (datetime.fromisoformat(m.group(1)) + timedelta(days=SHIFT_DAYS)).date().isoformat(), text)


def _plus_days(value: str, days: int) -> str:
    if not value:
        return value
    moved = datetime.fromisoformat(value.replace("Z", "+00:00")) + timedelta(days=days)
    return moved.isoformat().replace("+00:00", "Z")


def _respell(value: str, style: int) -> str:
    """One of four valid ISO-8601 spellings of the same instant."""
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value or ""):
        return value
    base = value[:-1]
    return [value, base + "+00:00", base + ".000Z", base.replace("T", " ") + "+00:00"][style % 4]


def transform(name: str, data_dir: Path, planted: set[str]) -> None:
    """Rewrite a private copy of the dataset in place according to the variant."""
    rng = random.Random(20260901)
    for path in sorted(data_dir.rglob("*.csv")):
        signals = path.parent.name == "signals"
        header, rows = _read(path)
        telemetry = path.stem == "telemetry_hourly"
        if name == "excel":
            _write(path, header, rows, excel=True)
            continue
        if name == "next_year":
            rows = [{k: _shift(v or "") for k, v in row.items()} for row in rows]
        elif not signals:
            continue
        elif name == "shuffled":
            rng.shuffle(rows)
        elif name == "twice":
            rows = rows + [dict(r) for r in rows]
        elif name == "extra_column":
            header = [*header, "source_internal_ref"]
            rows = [{**r, "source_internal_ref": f"ref-{i}"} for i, r in enumerate(rows)]
        elif name == "iso_spellings":
            rows = [{k: _respell(v, i) for k, v in r.items()} for i, r in enumerate(rows)]
        elif name == "corrupt_rows":
            broken = []
            for i, row in enumerate(rng.sample(rows, max(1, len(rows) // 50))):
                bad = dict(row)
                if telemetry:
                    bad["value" if i % 2 else "ts"] = "not-a-number" if i % 2 else "yesterday"
                else:
                    bad[ID_COLUMN[path.stem]] = f"BROKEN-{path.stem}-{i}" if i % 3 else ""
                    time_column = next(c for c in header if c.endswith(("_at", "_date", "_start", "_time", "_end")))
                    bad[time_column] = "31/02/2026"
                broken.append(bad)
            rows = rows + broken
        elif name == "lost_10pct":
            rows = [r for r in rows if rng.random() >= 0.10]
        elif name == "late_10pct" and "reported_at" in header:
            rows = [{**r, "reported_at": _plus_days(r["reported_at"], 3)} if rng.random() < 0.10 else r for r in rows]
        elif name == "noise_3x" and path.stem in {"security_alerts", "customer_complaints"}:
            id_column = ID_COLUMN[path.stem]
            copies = []
            for row in rows:
                if row[id_column] in planted:
                    continue
                for n in (1, 2):
                    copy = {**row, id_column: f"{row[id_column]}-N{n}"}
                    if "text" in copy:
                        copy["text"] = f"{copy['text']} Follow-up call {row[id_column]} number {n}."
                    copies.append(copy)
            rows = rows + copies
        _write(path, header, rows)


def run_variant(name: str) -> dict[str, Any]:
    from riskweave.evaluation import evaluate_replay, load_expected_outcomes
    from riskweave.runtime import build_runtime_services, compute_determinism_hash
    from riskweave.settings import Settings

    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory() as td:
            data_dir, eval_dir = Path(td) / "synthetic", Path(td) / "evaluation"
            shutil.copytree(DATA, data_dir)
            shutil.copytree(EVAL, eval_dir)
            expected = load_expected_outcomes(eval_dir)
            planted = {rid for s in expected["scenarios"] for rid in s.get("planted_records", [])}
            transform(name, data_dir, planted)
            window: dict[str, str] = {}
            if name == "next_year":
                sheet = eval_dir / "expected_outcomes.yaml"
                sheet.write_text(_shift(sheet.read_text(encoding="utf-8")), encoding="utf-8")
                expected = load_expected_outcomes(eval_dir)
            window = {"SIM_START": expected["timeline"]["start"], "SIM_END": expected["timeline"]["end"]}
            settings = Settings(
                _env_file=None, DB_PATH=str(Path(td) / "run.db"), DATASET_DIR=str(data_dir),
                CONFIG_DIR=str(ROOT / "code" / "config"), AUTO_RUN_TO="", LLM_PROVIDER="none", **window,
            )
            services = build_runtime_services(settings=settings, do_reset=True)
            summaries = services["runner"].run_until(settings.sim_end_dt)
            result = evaluate_replay(services, expected)
            digest = compute_determinism_hash(services)
    except Exception as exc:  # noqa: BLE001 - a crash is itself the result
        return {"name": name, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return {
        "name": name,
        "passed": result.metrics["scenarios_passed"],
        "total": result.metrics["scenarios_total"],
        "false_alerts": result.metrics["false_alerts"],
        "mean_lead_days": result.metrics["mean_lead_time_days"],
        "not_passed": {
            v.scenario_id: v.verdict for v in result.verdicts
            if v.verdict not in {"HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"}
        },
        "ingested": sum(s.ingested_count for s in summaries),
        "quarantined": sum(s.quarantined_count for s in summaries),
        "duplicates": sum(s.duplicates_count for s in summaries),
        "telemetry_rows": sum(s.telemetry_rows for s in summaries),
        "hash": digest,
        "seconds": round(time.perf_counter() - started, 1),
    }


def render(rows: list[dict[str, Any]]) -> str:
    clean = next((r for r in rows if r["name"] == "clean" and "error" not in r), None)
    lines = [
        "# Stress test: version A data, delivered the way real feeds arrive",
        "",
        "Generated by `code/scripts/run_stress.py` with the committed rules. Nothing is tuned to these results. The data",
        "is still synthetic, so this tests how the system copes with messy delivery, not accuracy on real data.",
        "",
        "| What happens to the feed | Scenarios | False alerts | Mean lead (d) | Same as clean run | Records | Set aside | Ignored as repeats | Seconds |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        label, must_match = VARIANTS[r["name"]]
        if "error" in r:
            lines.append(f"| {label} | **crashed**: {r['error']} | | | | | | | |")
            continue
        same = "-"
        if clean is not None and r["name"] != "clean":
            if must_match:
                same = "identical" if r["hash"] == clean["hash"] else "**different**"
            else:
                same = "not expected"
        missed = ", ".join(f"{k} {v}" for k, v in r["not_passed"].items())
        lines.append(
            f"| {label} | {r['passed']}/{r['total']}{' (' + missed + ')' if missed else ''} | {r['false_alerts']} | "
            f"{r['mean_lead_days']} | {same} | {r['ingested']} | {r['quarantined']} | {r['duplicates']} | {r['seconds']} |"
        )
    lines += [
        "",
        "\"Records\" counts accepted non-telemetry records. \"Identical\" means every score, state and cited record on every",
        "day matches the clean run. Times are with several replays running at once, so compare them with each other only.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "test-results")
    args = parser.parse_args()
    names = list(VARIANTS)
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        rows = list(pool.map(run_variant, names))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "stress.md").write_text(render(rows), encoding="utf-8")
    (args.out / "stress.json").write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(render(rows))


if __name__ == "__main__":
    main()
