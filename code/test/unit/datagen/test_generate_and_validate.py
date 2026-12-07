"""Unit tests for synthetic data generator and validator (T-DATA-01..03)."""

from __future__ import annotations

import csv
from pathlib import Path

import yaml

from datagen.generate import generate_dataset
from datagen.validate_data import FORBIDDEN_CELL_TOKENS, validate_dataset


def test_T_DATA_01_committed_data_validates(repo_root: Path) -> None:
    report = validate_dataset(repo_root / "code" / "data" / "synthetic")
    assert report.passed, f"Validation failed: {report.errors}"


def test_T_DATA_02_no_forbidden_tokens_in_signals(repo_root: Path) -> None:
    sig_dir = repo_root / "code" / "data" / "synthetic" / "signals"
    for csv_path in sorted(sig_dir.glob("*.csv")):
        if csv_path.name == "telemetry_hourly.csv":
            continue
        with csv_path.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                for val in row.values():
                    if not val:
                        continue
                    assert "FM-" not in val, f"FM- leaked in {csv_path.name}: {val}"
                    low = val.lower()
                    for tok in FORBIDDEN_CELL_TOKENS:
                        assert tok.lower() not in low, f"Forbidden token {tok!r} in {csv_path.name}: {val}"


def test_T_DATA_03_deterministic_and_variant_generation(tmp_path: Path) -> None:
    out1 = tmp_path / "run1"
    eval1 = tmp_path / "eval1"
    out2 = tmp_path / "run2"
    eval2 = tmp_path / "eval2"

    generate_dataset(seed=42, out_dir=out1, eval_out=eval1)
    generate_dataset(seed=42, out_dir=out2, eval_out=eval2)

    for fname in ("issues.csv", "incidents.csv", "security_alerts.csv", "telemetry_hourly.csv"):
        assert (out1 / "signals" / fname).read_text(encoding="utf-8") == (
            out2 / "signals" / fname
        ).read_text(encoding="utf-8")

    # the answer sheet names each story's own records, and each of them is really in the data
    answers = yaml.safe_load((eval1 / "expected_outcomes.yaml").read_text(encoding="utf-8"))
    in_data = " ".join(p.read_text(encoding="utf-8") for p in (out1 / "signals").glob("*.csv") if p.stem != "telemetry_hourly")
    novel = next(s for s in answers["scenarios"] if s["outcome"] == "NOVEL")
    assert len(novel["planted_records"]) >= 4 and novel["planted_series"]
    assert all(record_id in in_data for record_id in novel["planted_records"])

    # Variant mode produces valid shifted dataset
    v_out = tmp_path / "var1"
    v_eval = tmp_path / "veval1"
    generate_dataset(seed=42, out_dir=v_out, eval_out=v_eval, variant=1, jitter_days=1, noise_scale=1.1)
    v_report = validate_dataset(v_out)
    assert v_report.passed, f"Variant validation failed: {v_report.errors}"
