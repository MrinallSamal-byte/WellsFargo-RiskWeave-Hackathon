"""Multi-seed robustness benchmark across synthetic dataset seeds + delay perturbations."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from datagen.context import MAIN_SCENARIO_OFFSETS, OFFICIAL_DAYS
from datagen.generate import generate_dataset
from riskweave.evaluation import evaluate_replay, load_expected_outcomes
from riskweave.runtime import build_runtime_services
from riskweave.settings import Settings


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    cfg_dir = root / "code" / "config"
    out_dir = root / "artifacts" / "test-results"
    out_dir.mkdir(parents=True, exist_ok=True)

    seeds = [42, 7, 123]
    rows: list[dict[str, object]] = []

    for seed in seeds:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            data_dir = td_path / "synthetic"
            eval_dir = td_path / "evaluation"
            generate_dataset(seed=seed, out_dir=data_dir, eval_out=eval_dir, num_days=OFFICIAL_DAYS, scenario_offsets=MAIN_SCENARIO_OFFSETS)

            s = Settings(
                _env_file=None,
                DB_PATH=str(td_path / f"seed_{seed}.db"),
                DATASET_DIR=str(data_dir),
                CONFIG_DIR=str(cfg_dir),
                AUTO_RUN_TO="",
                LLM_PROVIDER="none",
            )
            t0 = time.perf_counter()
            svc = build_runtime_services(settings=s, do_reset=True)
            svc["runner"].run_until(s.sim_end_dt)
            dt = round(time.perf_counter() - t0, 2)
            expected = load_expected_outcomes(eval_dir)
            res = evaluate_replay(svc, expected)
            verdict_map = {v.scenario_id: v.verdict for v in res.verdicts}
            rows.append(
                {
                    "seed": seed,
                    "duration_s": dt,
                    "passed": res.metrics["scenarios_passed"],
                    "total": res.metrics["scenarios_total"],
                    "false_alerts": res.metrics["false_alerts"],
                    "mean_lead_time_days": res.metrics["mean_lead_time_days"],
                    "verdicts": verdict_map,
                    "audit_valid": res.audit_valid,
                }
            )

    lines = [
        "# Multi-Seed Robustness Report",
        "",
        "| Seed | Replay (s) | Passed | False Alerts | Mean Lead (d) | SCN-1..5 Verdicts | Audit |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        vstr = ", ".join(f"{k}:{v}" for k, v in dict(r["verdicts"]).items())  # type: ignore[arg-type]
        lines.append(
            f"| {r['seed']} | {r['duration_s']} | {r['passed']}/{r['total']} | {r['false_alerts']} | {r['mean_lead_time_days']} | {vstr} | {r['audit_valid']} |"
        )
    md = "\n".join(lines) + "\n"
    (out_dir / "robustness.md").write_text(md, encoding="utf-8")
    (out_dir / "robustness.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
