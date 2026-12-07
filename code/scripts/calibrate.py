"""Sensitivity & parameter sweep calibration utility for RiskWeave rules.yaml."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from riskweave.evaluation import evaluate_replay, load_expected_outcomes
from riskweave.runtime import build_runtime_services
from riskweave.settings import Settings, load_rules


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    data_dir = root / "code" / "data" / "synthetic"
    cfg_dir = root / "code" / "config"
    eval_dir = root / "code" / "data" / "evaluation"

    base_rules, _ = load_rules(cfg_dir)
    expected = load_expected_outcomes(eval_dir)

    candidates = [0.65, 0.70, 0.75]
    report: list[dict[str, object]] = []

    for th in candidates:
        rules = json.loads(json.dumps(base_rules))
        rules["thresholds"]["emerge"] = th
        with tempfile.TemporaryDirectory() as td:
            s = Settings(
                _env_file=None,
                DB_PATH=str(Path(td) / f"cal_{th}.db"),
                DATASET_DIR=str(data_dir),
                CONFIG_DIR=str(cfg_dir),
                AUTO_RUN_TO="",
            )
            svc = build_runtime_services(settings=s, rules=rules, do_reset=True)
            svc["runner"].run_until(s.sim_end_dt)
            res = evaluate_replay(svc, expected)
            report.append(
                {
                    "emerge_threshold": th,
                    "passed": res.metrics["scenarios_passed"],
                    "false_alerts": res.metrics["false_alerts"],
                    "mean_lead_time_days": res.metrics["mean_lead_time_days"],
                    "verdicts": {v.scenario_id: v.verdict for v in res.verdicts},
                }
            )

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
