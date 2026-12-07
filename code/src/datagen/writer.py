"""Deterministic CSV and evaluation-file writer (PLAN.md §9.2, §9.5, §9.6)."""

from __future__ import annotations

import csv
import math
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

from datagen.context import DataGenContext, day_dt, iso_z

REFERENCE_SCHEMAS: dict[str, list[str]] = {
    "org_units.csv": ["org_unit_id", "name"],
    "applications.csv": ["app_id", "name", "criticality", "tier", "owner_ou", "notes"],
    "app_dependencies.csv": ["from_id", "to_id", "dependency_type"],
    "processes.csv": ["process_id", "name", "criticality"],
    "app_process_map.csv": ["app_id", "process_id"],
    "vendors.csv": ["vendor_id", "name", "service", "criticality"],
    "risk_themes.csv": ["theme_id", "name", "description", "appetite"],
    "failure_modes.csv": ["fm_id", "theme_id", "name", "description", "keywords", "typical_signals"],
    "controls.csv": ["control_id", "name", "control_type", "frequency_days", "owner_ou"],
    "control_mappings.csv": ["control_id", "target_id", "relation"],
    "kri_definitions.csv": ["kri_id", "name", "unit", "direction", "amber", "red", "frequency", "monitors"],
    "metric_definitions.csv": ["metric_id", "app_id", "unit", "direction", "baseline_mean", "baseline_std", "min_mad", "min_val", "max_val"],
}

SIGNAL_SCHEMAS: dict[str, list[str]] = {
    "issues.csv": ["issue_id", "version", "opened_at", "reported_at", "title", "description", "severity", "status", "owner_ou", "app_ids", "control_ids", "due_date", "closed_at", "category"],
    "operational_risk_events.csv": ["ore_id", "event_date", "reported_at", "discovered_at", "title", "description", "event_type", "gross_loss_amount", "recovery_amount", "currency", "app_ids", "process_ids", "status"],
    "incidents.csv": ["incident_id", "version", "start_time", "end_time", "reported_at", "title", "description", "severity", "status", "app_ids", "vendor_ids", "customers_affected", "root_cause_category", "linked_change_id"],
    "control_tests.csv": ["test_id", "control_id", "test_date", "reported_at", "period_start", "period_end", "result", "sample_size", "exceptions", "tester_notes"],
    "defects.csv": ["defect_id", "created_at", "reported_at", "app_id", "component", "title", "description", "priority", "status", "fixed_in_change_id"],
    "kri_observations.csv": ["obs_id", "kri_id", "period_end", "reported_at", "value", "rag", "commentary"],
    "telemetry_hourly.csv": ["ts", "app_id", "metric_id", "value", "unit"],
    "security_alerts.csv": ["alert_id", "detected_at", "reported_at", "alert_type", "severity", "app_id", "src_asn", "src_ip_range", "count_events", "status", "analyst_note"],
    "customer_complaints.csv": ["complaint_id", "received_at", "reported_at", "channel", "product", "category", "text", "app_id", "resolution_status", "resolution_code"],
    "change_events.csv": ["change_id", "planned_start", "actual_start", "reported_at", "app_id", "change_type", "title", "description", "risk_rating", "outcome", "approved_by_ou"],
    "business_events.csv": ["event_id", "start_time", "end_time", "reported_at", "event_type", "title", "description", "app_ids", "expected_volume_uplift_pct", "source"],
}


def _assign_ids(rows: list[dict[str, Any]], id_col: str, prefix: str, sort_cols: tuple[str, ...], ctx: DataGenContext) -> list[dict[str, Any]]:
    """Sort rows chronologically and assign shuffled deterministic IDs (shared by _group_key)."""
    ordered = sorted(rows, key=lambda r: tuple(str(r.get(c, "")) for c in sort_cols))
    unique_groups: list[str] = []
    seen_groups: set[str] = set()
    for idx, r in enumerate(ordered):
        gk = str(r.get("_group_key") or f"ROW_{idx}")
        r["_resolved_gk"] = gk
        if gk not in seen_groups:
            seen_groups.add(gk)
            unique_groups.append(gk)
    perm = ctx.rng.permutation(len(unique_groups)) + 1
    gk_to_id = {gk: f"{prefix}-{int(num):05d}" for gk, num in zip(unique_groups, perm)}
    for r in ordered:
        r[id_col] = gk_to_id[r["_resolved_gk"]]
    return ordered


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in columns})


# Telemetry series omitted by the "lean" profile: generic metrics that no scenario or false lead modifies
# (cpu_pct everywhere; error_rate_pct except on the payment gateway, where SCN-2 drives it).
LEAN_KEEP_ERROR_RATE_APPS = {"APP-PGW"}


def _keep_series(ctx: DataGenContext, app_id: str, metric_id: str) -> bool:
    """Return True if a telemetry series is written under the context's telemetry profile."""
    if ctx.telemetry_profile != "lean":
        return True
    if metric_id == "cpu_pct":
        return False
    if metric_id == "error_rate_pct" and app_id not in LEAN_KEEP_ERROR_RATE_APPS:
        return False
    return True


def write_synthetic_dataset(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]], out_dir: Path) -> None:
    """Write all reference and signal CSVs into out_dir."""
    if ctx.telemetry_profile == "lean":
        refs = dict(refs)
        refs["metric_definitions"] = [m for m in refs["metric_definitions"] if _keep_series(ctx, m["app_id"], m["metric_id"])]
    ref_dir = out_dir / "reference"
    sig_dir = out_dir / "signals"
    ref_dir.mkdir(parents=True, exist_ok=True)
    sig_dir.mkdir(parents=True, exist_ok=True)

    for fname, cols in REFERENCE_SCHEMAS.items():
        key = fname[:-4]
        _write_csv(ref_dir / fname, cols, refs[key])

    drop = {x.strip().upper() for x in (ctx.drop_source or "").split(",") if x.strip()}

    mapping = [
        ("issues.csv", "issue_id", "ISS", ("opened_at", "reported_at", "title"), ctx.issues, "ISSUE"),
        ("operational_risk_events.csv", "ore_id", "ORE", ("event_date", "reported_at", "title"), ctx.ores, "ORE"),
        ("incidents.csv", "incident_id", "INC", ("start_time", "reported_at", "title"), ctx.incidents, "INCIDENT"),
        ("control_tests.csv", "test_id", "CT", ("test_date", "reported_at", "control_id"), ctx.control_tests, "CONTROL_TEST"),
        ("defects.csv", "defect_id", "DEF", ("created_at", "reported_at", "title"), ctx.defects, "DEFECT"),
        ("kri_observations.csv", "obs_id", "KRI-OBS", ("period_end", "reported_at", "kri_id"), ctx.kri_observations, "KRI"),
        ("security_alerts.csv", "alert_id", "ALT", ("detected_at", "reported_at", "alert_type"), ctx.security_alerts, "SECURITY_ALERT"),
        ("customer_complaints.csv", "complaint_id", "CMP", ("received_at", "reported_at", "text"), ctx.complaints, "COMPLAINT"),
        ("change_events.csv", "change_id", "CHG", ("planned_start", "reported_at", "title"), ctx.changes, "CHANGE"),
        ("business_events.csv", "event_id", "EVT", ("start_time", "reported_at", "title"), ctx.business_events, "BUSINESS_EVENT"),
    ]

    for fname, id_col, prefix, sort_cols, rows, stype in mapping:
        cols = SIGNAL_SCHEMAS[fname]
        if stype in drop:
            _write_csv(sig_dir / fname, cols, [])
            continue
        assigned = _assign_ids(rows, id_col, prefix, sort_cols, ctx)
        for row in assigned:
            if row.get("_story"):
                planted = ctx.planted_records.setdefault(row["_story"], [])
                if row[id_col] not in planted:
                    planted.append(row[id_col])
        _write_csv(sig_dir / fname, cols, assigned)

    # Telemetry hourly
    tel_path = sig_dir / "telemetry_hourly.csv"
    with tel_path.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(SIGNAL_SCHEMAS["telemetry_hourly.csv"])
        if "TELEMETRY" not in drop:
            sorted_keys = sorted((k for k in ctx.telemetry.keys() if _keep_series(ctx, k[0], k[1])), key=lambda k: (k[0], k[1]))
            total_hours = ctx.num_days * 24
            ts_strings = [iso_z(day_dt(1, hour=0) + timedelta(hours=h)) for h in range(total_hours)]
            for h in range(total_hours):
                ts = ts_strings[h]
                for aid, mid in sorted_keys:
                    unit = ctx.telemetry[(aid, mid)]["unit"]
                    val = float(ctx.telemetry[(aid, mid)]["values"][h])
                    writer.writerow([ts, aid, mid, "" if math.isnan(val) else f"{val:.4f}", unit])


def _shift_date(day_num: int, shift: int) -> str:
    return day_dt(day_num + shift, hour=0).strftime("%Y-%m-%d")


def write_evaluation_files(ctx: DataGenContext, eval_out: Path) -> None:
    """Write evaluation-only expected_outcomes.yaml and scenario_narrative.md (PLAN.md §9.5)."""
    eval_out.mkdir(parents=True, exist_ok=True)
    s1 = ctx.scenario_shifts.get("SCN-1", 0)
    s2 = ctx.scenario_shifts.get("SCN-2", 0)
    s3 = ctx.scenario_shifts.get("SCN-3", 0)
    s4 = ctx.scenario_shifts.get("SCN-4", 0)
    s5 = ctx.scenario_shifts.get("SCN-5", 0)

    outcomes = {
        "seed": ctx.seed,
        "variant": ctx.variant,
        "timeline": {
            "start": "2026-09-01T00:00:00Z",
            "end": f"{_shift_date(ctx.num_days, 0)}T23:59:59Z",
            "day1": "2026-09-01",
        },
        "version": {
            "scenario_offsets": dict(sorted(ctx.scenario_offsets.items())),
            "scenarios_enabled": sorted(ctx.scenarios_enabled) if ctx.scenarios_enabled is not None else "ALL",
            "dropped_sources": ctx.drop_source or None,
            "noise_scale": ctx.noise_scale,
            "num_days": ctx.num_days,
        },
        "scenarios": [
            {
                "id": "SCN-1",
                "outcome": "TRUE_EMERGENCE",
                "priority": "P0",
                "expected_failure_mode": "FM-ATO",
                "expected_state": "EMERGING",
                "detection_window": {"earliest": _shift_date(33, s1), "latest": _shift_date(39, s1)},
                "materialisation": _shift_date(41, s1),
                "expected_entities_any_of": [["APP-MOB"], ["APP-FRD", "CTL-FRD-03"], ["APP-P2P", "PRC-P2P"]],
                "supporting_evidence_types": [
                    "CHANGE", "DEFECT", "ANOMALY_EPISODE", "CONTROL_TEST", "COMPLAINT",
                    "ISSUE", "SECURITY_ALERT", "INCIDENT", "KRI", "ORE",
                ],
                "max_state_before": {"date": _shift_date(29, s1), "state": "WATCH"},
            },
            {
                "id": "SCN-2",
                "outcome": "TRUE_EMERGENCE",
                "priority": "P1",
                "expected_failure_mode": "FM-CAP",
                "expected_state": "EMERGING",
                "detection_window": {"earliest": _shift_date(58, s2), "latest": _shift_date(61, s2)},
                "materialisation": _shift_date(62, s2),
                "expected_entities_any_of": [["APP-PGW"], ["CTL-CAP-01", "CTL-CAP-02"]],
                "supporting_evidence_types": ["CHANGE", "ANOMALY_EPISODE", "DEFECT", "INCIDENT", "CONTROL_TEST", "KRI", "ISSUE", "COMPLAINT"],
            },
            {
                "id": "SCN-3",
                "outcome": "NO_EMERGENCE",
                "priority": "P0",
                "forbidden_states": ["EMERGING", "NEEDS_INVESTIGATION"],
                "failure_modes": ["FM-CAP", "FM-CNP", "FM-ATO"],
                "evidence_period": [_shift_date(44, s3), _shift_date(50, s3)],
                "must_decay_to_none_by": _shift_date(53, s3),
                "expected_entities_any_of": [["APP-PGW", "APP-CRD", "APP-P2P", "APP-MKT"]],
            },
            {
                "id": "SCN-4",
                "outcome": "AMBIGUOUS",
                "priority": "P0",
                "expected_failure_mode": "FM-TPV",
                "expected_state": "NEEDS_INVESTIGATION",
                "detection_window": {"earliest": _shift_date(36, s4), "latest": _shift_date(45, s4)},
                "forbidden_states": ["EMERGING"],
                "expected_uncertainty_reasons": ["LATE_ARRIVAL", "DATA_GAP", "CONTRADICTION"],
                "expected_entities_any_of": [["APP-CRD", "VND-TKV", "CTL-TPV-01"]],
            },
            {
                "id": "SCN-5",
                "outcome": "NOVEL",
                "priority": "P1",
                "expected_state": "NOVEL_CANDIDATE",
                "expected_entities_any_of": [["APP-LDG"], ["APP-P2P"]],
                "detection_window": {"earliest": _shift_date(58, s5), "latest": _shift_date(66, s5)},
            },
        ],
        "non_alerts": [
            {"id": "NL-1", "date": _shift_date(12, 0), "entities": ["APP-P2P"], "confused_fm": "FM-ATO"},
            {"id": "NL-2", "date": _shift_date(17, 0), "entities": ["APP-WEB"], "confused_fm": "FM-CAP"},
            {"id": "NL-3", "date": _shift_date(27, 0), "entities": ["APP-WEB"], "confused_fm": "FM-DDOS"},
            {"id": "NL-4", "dates": [_shift_date(9, 0), _shift_date(47, 0)], "entities": ["APP-NTF"], "confused_fm": "FM-CAP"},
            {"id": "NL-5", "dates": [_shift_date(8, 0), _shift_date(19, 0)], "entities": ["APP-CRM", "APP-MKT", "APP-NTF"], "confused_fm": "FM-CHG"},
            {"id": "NL-6", "date": _shift_date(52, 0), "entities": ["APP-CRD"], "confused_fm": "FM-CNP"},
            {"id": "NL-7", "date": _shift_date(47, 0), "entities": ["APP-IAM", "APP-WEB"], "kind": "FEED_SILENCE"},
        ],
    }

    if ctx.scenarios_enabled is not None:
        outcomes["scenarios"] = [s for s in outcomes["scenarios"] if s["id"] in ctx.scenarios_enabled]
    for scenario in outcomes["scenarios"]:
        scenario["planted_records"] = sorted(ctx.planted_records.get(scenario["id"], []))
        scenario["planted_series"] = [dict(entry) for entry in ctx.planted_series.get(scenario["id"], [])]
    (eval_out / "expected_outcomes.yaml").write_text(
        yaml.safe_dump(outcomes, sort_keys=False), encoding="utf-8"
    )

    narrative = """# Scenario Narrative (Evaluation-Only)

This file documents the ground-truth scenarios generated for Meridian Digital Bank (D1 = 2026-09-01 to D__LAST_DAY_NUM__ = __LAST_DAY__).
The detection system is strictly isolated from this directory.

1. **SCN-1 (TRUE_EMERGENCE — FM-ATO, window D33..D39, materialises D41):**
   Release 7.4 introduces a mobile device-fingerprint SDK race leaving `deviceId` empty. The P2P velocity rule
   (`CTL-FRD-03`) silently treats missing device attributes as pass. After temporary hotfix recovery D30..D32,
   null rate climbs again on D33 while credential stuffing surges, SMS OTP degrades into email fallback (D34),
   KRIs turn Amber (D35/D37), and small fraud OREs escalate until a $186k weekend drain on D41.

2. **SCN-2 (TRUE_EMERGENCE — FM-CAP, window D58..D61, materialises D62):**
   Payment gateway DB connection pool is downsized (D51), causing climbing pool utilization and 504s. `CTL-CAP-01`
   is Ineffective because autoscaling only watches CPU. Pod restarts yield a temporary 36h recovery (D56..D57),
   followed by Sev3 timeouts, Amber KRI-03, and a Sev2 outage on D62.

3. **SCN-3 (NO_EMERGENCE — Festive Cashback Campaign, D44..D50):**
   A planned promotional campaign (`expected_volume_uplift_pct=60`) drives +60% request volume and promotional
   cashback complaints while pool utilization remains healthy and `CTL-CAP-01` tests Effective. Anomalies are
   explained by the business event and decay cleanly after D50.

4. **SCN-4 (AMBIGUOUS — FM-TPV, window D36..D45):**
   KRI-04 reaches Amber (D28), an incident on D32 arrives late on D36 (`LATE_ARRIVAL`), 40h of `APP-CRD` telemetry
   are missing D33..D34 (`DATA_GAP`), vendor notice claims normal operations (D35, `CONTRADICTION`), and a
   `CTL-TPV-01` Effective test covers only D22..D31 (stale sample period). System must surface `NEEDS_INVESTIGATION`,
   never `EMERGING`.

5. **SCN-5 (NOVEL — Duplicate Debits, window D58..D66):**
   Broken idempotency in `APP-P2P` release 3.2 causes double postings in `APP-LDG` (`duplicate_postings`,
   `refund_count`, KRI-05 Amber, ORE refunds, customer double-charge complaints, `CTL-REC-01` issue). No failure
   mode in the taxonomy covers data integrity / duplicate postings (`RT-DATA`), so RiskWeave discovers a
   `NOVEL_CANDIDATE`.

6. **Noise & False Leads (NL-1..NL-7):**
   Isolated single-point anomalies, family-member P2P error, WAF-mitigated bot/card-testing bursts, coincidental
   changes, and a D47 06:00–16:00 SIEM feed silence with delayed 18:00 backlog arrival.
"""
    narrative = narrative.replace("__LAST_DAY_NUM__", str(ctx.num_days)).replace("__LAST_DAY__", _shift_date(ctx.num_days, 0))
    (eval_out / "scenario_narrative.md").write_text(narrative, encoding="utf-8")
