"""Generate the official dataset versions A–E (Challenge_Overview.md §5) and, optionally, the B–E report.

One script, fixed seeds, explicit parameters. Every version shares the same schemas and the same 90-day window
(D1 = 2026-09-01 … D90 = 2026-11-29): Days 1–34 are a quiet baseline, the emerging risk starts on or after Day 35 and
develops over roughly 3–4 weeks, and Days 65–90 are a tail where lagging evidence arrives and decoys have died away.

    A main     primary scenario, used for building and tuning     -> code/data/synthetic + code/data/evaluation
    B reseed   same story, different random seed (different noise) -> code/data/versions/B_reseed
    C shifted  the real risks start two weeks later                -> code/data/versions/C_shifted
    D null     baseline, noise and decoys only: nothing should reach investigation -> code/data/versions/D_null
    E hard     a supporting source removed (security alerts) and a noisier background -> code/data/versions/E_hard

Each version folder has `synthetic/` (detector input) and `evaluation/` (EVALUATION-ONLY expected outcomes; the
detector never reads it). Detection is tuned on A only; B–E are replayed with identical rules, weights and thresholds.

Usage (from repo root):
    PYTHONPATH=code:code/src python code/scripts/generate_datasets.py              # generate A–E
    PYTHONPATH=code:code/src python code/scripts/generate_datasets.py --evaluate   # + replay and write the report
    PYTHONPATH=code:code/src python code/scripts/generate_datasets.py --only C_shifted --evaluate
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "code", ROOT / "code" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from datagen.context import MAIN_SCENARIO_OFFSETS, OFFICIAL_DAYS  # noqa: E402
from datagen.generate import generate_dataset  # noqa: E402

DAYS = OFFICIAL_DAYS
DAY1 = datetime(2026, 9, 1, tzinfo=timezone.utc)
SIM_END = (DAY1 + timedelta(days=DAYS - 1)).strftime("%Y-%m-%dT23:59:59Z")
MAIN_OFFSETS = dict(MAIN_SCENARIO_OFFSETS)


@dataclass(frozen=True)
class Version:
    key: str
    title: str
    purpose: str
    seed: int = 42
    offsets: dict[str, int] = field(default_factory=lambda: dict(MAIN_OFFSETS))
    scenarios: list[str] | None = None
    drop: str | None = None
    noise_scale: float = 1.0
    risk_present: bool = True


VERSIONS: list[Version] = [
    Version("A_main", "A. main", "Primary scenario; the only version used for building and tuning."),
    Version("B_reseed", "B. reseed", "Same story with a different random seed: different noise, same risks.", seed=7),
    Version(
        "C_shifted",
        "C. shifted",
        "The two real risks start two weeks later than in A (account takeover from D50, capacity from D65). The duplicate "
        "debits start one week later; the vendor story does not move.",
        offsets={"SCN-1": 28, "SCN-2": 14, "SCN-4": 7, "SCN-5": 7},
    ),
    Version("D_null", "D. null", "Baseline, noise and decoys only. Correct outcome: nothing reaches investigation.", scenarios=["SCN-3"], risk_present=False),
    Version("E_hard", "E. hard", "Security-alert feed removed and a 30% noisier background; weaker evidence.", drop="SECURITY_ALERT", noise_scale=1.3),
]


def out_dirs(v: Version) -> tuple[Path, Path]:
    if v.key == "A_main":
        return ROOT / "code" / "data" / "synthetic", ROOT / "code" / "data" / "evaluation"
    base = ROOT / "code" / "data" / "versions" / v.key
    return base / "synthetic", base / "evaluation"


def count_rows(syn: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sub in ("signals", "reference"):
        for f in sorted((syn / sub).glob("*.csv")):
            with f.open(encoding="utf-8") as fh:
                counts[f"{sub}/{f.stem}"] = max(0, sum(1 for _ in csv.reader(fh)) - 1)
    return counts


def timing_error(became: str | None, start: str | None, end: str | None) -> int | None:
    """Days outside the detection window (negative = early, positive = late, 0 = inside), None if never detected."""
    if not became or not start or not end:
        return None
    b, s, e = (datetime.fromisoformat(x) for x in (became, start, end))
    return (b - s).days if b < s else (b - e).days if b > e else 0


def evaluate(v: Version, syn: Path, ev: Path) -> dict[str, Any]:
    """Replay one version end to end in an isolated temp DB and summarise it for the report."""
    from riskweave.evaluation import evaluate_replay, load_expected_outcomes
    from riskweave.runtime import build_runtime_services, compute_determinism_hash
    from riskweave.settings import Settings

    with tempfile.TemporaryDirectory() as td:
        settings = Settings(
            _env_file=None,
            DB_PATH=str(Path(td) / "eval.db"),
            DATASET_DIR=str(syn),
            CONFIG_DIR=str(ROOT / "code" / "config"),
            AUTO_RUN_TO="",
            LLM_PROVIDER="none",
            SIM_END=SIM_END,
        )
        t0 = time.perf_counter()
        svc = build_runtime_services(settings=settings, do_reset=True)
        svc["runner"].run_until(settings.sim_end_dt)
        svc["determinism_hash"] = compute_determinism_hash(svc)
        res = evaluate_replay(svc, load_expected_outcomes(ev))
        hyp_repo = svc["repos"]["hypothesis"]
        hyps = hyp_repo.list_hypotheses()
        histories = {h.hypothesis_id: hyp_repo.history(h.hypothesis_id) for h in hyps}
        insights = {i.insight_id: i for i in svc["repos"]["insight"].list_all()}
        duration = round(time.perf_counter() - t0, 1)

    def final_state(insight_id: str | None) -> str | None:
        ins = insights.get(insight_id or "")
        hist = histories.get(ins.hypothesis_id, []) if ins else []
        return str(hist[-1].state) if hist else (str(ins.state) if ins else None)

    rows = []
    for vd in res.verdicts:
        rows.append(
            {
                "scenario": vd.scenario_id,
                "type": vd.outcome_type,
                "expected": vd.expected,
                "verdict": vd.verdict,
                "detected_on": vd.became_significant_at,
                "window": [vd.window_start, vd.window_end],
                "timing_error_days": timing_error(vd.became_significant_at, vd.window_start, vd.window_end)
                if vd.outcome_type in {"TRUE_EMERGENCE", "NOVEL", "AMBIGUOUS"}
                else None,
                "lead_days": vd.lead_time_days,
                "final_state": final_state(vd.insight_id) or vd.actual_state,
            }
        )
    # Null check: did anything at all reach investigation (or emergence) at any point of the replay?
    reached = sorted(
        {
            f"{h.failure_mode_id} on {', '.join(h.scope_entities[:2])} ({s.state} {s.tick.strftime('%Y-%m-%d')})"
            for h in hyps
            for s in histories[h.hypothesis_id][:]
            if str(s.state) in {"NEEDS_INVESTIGATION", "EMERGING"}
            and not any(str(x.state) in {"NEEDS_INVESTIGATION", "EMERGING"} for x in histories[h.hypothesis_id][: histories[h.hypothesis_id].index(s)])
        }
    )
    return {
        "metrics": res.metrics,
        "audit_valid": res.audit_valid,
        "replay_seconds": duration,
        "scenarios": rows,
        "non_alert_failures": [c["id"] for c in res.non_alert_checks if not c["ok"]],
        "reached_investigation": reached,
        "novel_candidates": sum(1 for i in insights.values() if str(i.state) == "NOVEL_CANDIDATE"),
    }


def render_report(entries: list[dict[str, Any]]) -> str:
    L = [
        "# Dataset versions A–E: results",
        "",
        f"Generated by `code/scripts/generate_datasets.py --evaluate`. All versions: {DAYS} days "
        f"(D1 = {DAY1.date()} … D{DAYS} = {(DAY1 + timedelta(days=DAYS - 1)).date()}), same schemas. "
        "Rules, weights and thresholds were tuned on **A only** and left unchanged for B–E.",
        "",
        "| Version | Rows | Passed | False alerts | Mean lead (d) | Reached investigation | Novel patterns (off story) | Audit |",
        "|---|---:|---|---:|---:|---|---|---|",
    ]
    for e in entries:
        ev = e.get("evaluation")
        if not ev:
            L.append(f"| {e['title']} | {e['rows_total']:,} | — | — | — | — | — | — |")
            continue
        m = ev["metrics"]
        reach = "none" if not ev["reached_investigation"] else f"{len(ev['reached_investigation'])} hypotheses"
        L.append(
            f"| {e['title']} | {e['rows_total']:,} | {m['scenarios_passed']}/{m['scenarios_total']} | {m['false_alerts']} | "
            f"{m['mean_lead_time_days'] if m['mean_lead_time_days'] is not None else '—'} | {reach} | {m['novel_patterns_raised']} ({m['novel_patterns_off_story']}) | {'valid' if ev['audit_valid'] else 'BROKEN'} |"
        )
    for e in entries:
        ev = e.get("evaluation")
        if not ev:
            continue
        L += ["", f"## {e['title']}", "", e["purpose"], ""]
        L += ["| Scenario | Type | Expected | Verdict | Detected on | Window | Timing error (d) | Lead (d) | Final state |", "|---|---|---|---|---|---|---:|---:|---|"]
        for r in ev["scenarios"]:
            w = f"{r['window'][0] or '—'} → {r['window'][1] or '—'}"
            te = "—" if r["timing_error_days"] is None else f"{r['timing_error_days']:+d}" if r["timing_error_days"] else "0"
            L.append(
                f"| {r['scenario']} | {r['type']} | {r['expected']} | {r['verdict']} | {r['detected_on'] or '—'} | {w} | {te} | "
                f"{r['lead_days'] if r['lead_days'] is not None else '—'} | {r['final_state'] or '—'} |"
            )
        if ev["non_alert_failures"]:
            L.append(f"\nNoise / false-lead checks failed: {', '.join(ev['non_alert_failures'])}.")
        if not e["risk_present"]:
            L.append(
                "\n**Null check:** "
                + ("nothing reached investigation or emergence at any point. ✔" if not ev["reached_investigation"] else "reached investigation: " + "; ".join(ev["reached_investigation"]))
                + f" Novel patterns raised for triage: {ev['metrics']['novel_patterns_raised']}."
            )
    L += [
        "",
        "Timing error: days between the date a risk became significant and its detection window (negative = early, "
        "positive = late, 0 = inside). Lead: days of warning before the risk materialised.",
        "",
        "False alerts count EMERGING and NEEDS_INVESTIGATION only. Novel patterns are listed separately: the number raised "
        "and, in brackets, how many are never mostly the planted novel story. The novel verdict is the first day a pattern has "
        "at least half of its records planted for that story.",
    ]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate dataset versions A–E")
    parser.add_argument("--only", default=None, help="Version key, e.g. C_shifted")
    parser.add_argument("--evaluate", action="store_true", help="Replay each version and write artifacts/test-results/versions_report.md")
    args = parser.parse_args(argv)

    chosen = [v for v in VERSIONS if not args.only or v.key == args.only]
    if not chosen:
        parser.error(f"unknown version {args.only}; choose from {[v.key for v in VERSIONS]}")

    entries: list[dict[str, Any]] = []
    for v in chosen:
        syn, ev = out_dirs(v)
        generate_dataset(
            seed=v.seed,
            out_dir=syn,
            eval_out=ev,
            num_days=DAYS,
            scenario_offsets=v.offsets,
            scenarios=v.scenarios,
            drop_source=v.drop,
            noise_scale=v.noise_scale,
        )
        counts = count_rows(syn)
        entry: dict[str, Any] = {**asdict(v), "days": DAYS, "rows_total": sum(counts.values()), "rows": counts, "path": str(syn.relative_to(ROOT))}
        if args.evaluate:
            entry["evaluation"] = evaluate(v, syn, ev)
            m = entry["evaluation"]["metrics"]
            print(f"{v.title:<11} rows={entry['rows_total']:>7,}  passed={m['scenarios_passed']}/{m['scenarios_total']}  false_alerts={m['false_alerts']}", flush=True)
        else:
            print(f"{v.title:<11} rows={entry['rows_total']:>7,}  -> {entry['path']}", flush=True)
        entries.append(entry)

    if not args.only:
        vdir = ROOT / "code" / "data" / "versions"
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "manifest.json").write_text(json.dumps([{k: e[k] for k in e if k != "evaluation"} for e in entries], indent=2), encoding="utf-8")
        if args.evaluate:
            out = ROOT / "artifacts" / "test-results"
            out.mkdir(parents=True, exist_ok=True)
            (out / "versions_results.json").write_text(json.dumps(entries, indent=2, default=str), encoding="utf-8")
            (out / "versions_report.md").write_text(render_report(entries), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
