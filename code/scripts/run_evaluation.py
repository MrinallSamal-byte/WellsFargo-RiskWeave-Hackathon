"""Run full offline RiskWeave replay evaluation, baselines, and generate benchmark artifacts."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from riskweave.evaluation import (
    evaluate_replay,
    load_expected_outcomes,
    render_evaluation_markdown,
    run_baselines,
)
from riskweave.runtime import build_runtime_services, compute_determinism_hash
from riskweave.settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run RiskWeave offline evaluation and baselines")
    root = Path(__file__).resolve().parents[2]
    parser.add_argument("--out", default=str(root / "artifacts" / "test-results"))
    parser.add_argument("--dataset", default=None, help="Dataset dir (default: code/data/synthetic)")
    parser.add_argument("--eval-dir", default=None, help="Evaluation-only dir (default: code/data/evaluation)")
    parser.add_argument("--sim-end", default=None, help="Override SIM_END for longer datasets, e.g. 2026-11-29T23:59:59Z")
    args = parser.parse_args(argv)

    data_dir = Path(args.dataset) if args.dataset else root / "code" / "data" / "synthetic"
    cfg_dir = root / "code" / "config"
    eval_dir = Path(args.eval_dir) if args.eval_dir else root / "code" / "data" / "evaluation"
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        settings = Settings(
            _env_file=None,
            DB_PATH=str(Path(td) / "eval.db"),
            DATASET_DIR=str(data_dir),
            CONFIG_DIR=str(cfg_dir),
            AUTO_RUN_TO="",
            LLM_PROVIDER="none",
            **({"SIM_END": args.sim_end} if args.sim_end else {}),
        )
        t0 = time.perf_counter()
        svc = build_runtime_services(settings=settings, do_reset=True)
        svc["runner"].run_until(settings.sim_end_dt)
        duration_s = time.perf_counter() - t0
        svc["determinism_hash"] = compute_determinism_hash(svc)

        expected = load_expected_outcomes(eval_dir)
        ev_res = evaluate_replay(svc, expected)
        ev_res.replay_duration_s = round(duration_s, 2)
        baselines = run_baselines(data_dir, expected)
        md = render_evaluation_markdown(ev_res, baselines=baselines)

    (out_dir / "evaluation_report.md").write_text(md, encoding="utf-8")
    payload = {
        "replay_duration_s": ev_res.replay_duration_s,
        "determinism_hash": ev_res.determinism_hash,
        "audit_valid": ev_res.audit_valid,
        "metrics": ev_res.metrics,
        "verdicts": [v.__dict__ for v in ev_res.verdicts],
        "non_alert_checks": ev_res.non_alert_checks,
        "baselines": baselines,
        "p_curves": ev_res.p_curves,
    }
    (out_dir / "evaluation_results.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    # The Evaluation screen shows the committed results before anyone runs a fresh evaluation. Refresh its copy
    # whenever the committed artifacts are refreshed (default --out), so the two never disagree.
    if out_dir.resolve() == (root / "artifacts" / "test-results").resolve():
        snap = root / "code" / "web" / "src" / "data" / "evaluation_snapshot.json"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(json.dumps({"results": payload, "markdown": md}, indent=2, default=str), encoding="utf-8")

    # Also write baselines comparison markdown
    ids = [v.scenario_id for v in ev_res.verdicts]
    b_lines = [
        "# Baseline Comparison Report",
        "",
        "| System | " + " | ".join(ids) + " | Passed | Alerting system-days |",
        "|---|" + "---|" * (len(ids) + 2),
        "| **RiskWeave** | " + " | ".join(v.verdict for v in ev_res.verdicts)
        + f" | **{ev_res.metrics['scenarios_passed']}/{ev_res.metrics['scenarios_total']}** | - |",
    ]
    for b in baselines:
        b_lines.append(
            "| " + b["baseline"].replace("|", "\\|") + " | " + " | ".join(b["verdicts"].get(i, "-") for i in ids)
            + f" | {b['passed']}/{len(ids)} | {b['alerting_system_days']} |"
        )
    b_lines += [
        "",
        "How verdicts are decided (`code/src/riskweave/evaluation/baselines.py`): each baseline is one threshold rule, and",
        "every verdict is computed from its own alerts. An alert counts for a scenario when it points at one of the",
        "scenario's expected systems or failure modes. For true and novel emergence the first such alert inside the window",
        "is a HIT, earlier is EARLY, later is LATE. A threshold rule cannot answer \"needs investigation\", so an alert on",
        "the ambiguous scenario is OVERCONFIDENT. For the novel scenario a baseline only has to point at an affected system,",
        "which is easier than the rule RiskWeave must meet (a pattern made mostly of the planted records). The rules are untuned.",
    ]
    (out_dir / "baselines.md").write_text("\n".join(b_lines) + "\n", encoding="utf-8")

    print(md)
    print(f"\nReplay duration: {duration_s:.2f}s")
    print(f"Determinism hash: {ev_res.determinism_hash}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
