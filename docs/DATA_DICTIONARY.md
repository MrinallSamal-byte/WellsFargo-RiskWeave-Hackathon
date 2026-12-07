# Synthetic Data Dictionary (`code/data/synthetic/`)

> Fictional enterprise: **Meridian Digital Bank** · Simulated timeline: **D1 = 2026-09-01T00:00:00Z** to **D90 = 2026-11-29T23:59:59Z** (UTC). Days 1–34 are a quiet baseline; risks start on or after Day 35; Days 65–90 are a tail. Dataset versions A–E: see `code/data/versions/` and `artifacts/test-results/versions_report.md`.
> All IP addresses use RFC 5737 TEST-NET blocks (`198.51.100.0/24`, `203.0.113.0/24`), ASNs use private range `64512–65534`, and zero real personal or organizational data is included.

## 1. Reference Files (`code/data/synthetic/reference/`)

| File | Primary Key | Columns | Purpose |
|---|---|---|---|
| `org_units.csv` | `org_unit_id` | `org_unit_id, name` | Accountable organizational units (`OU-*`) |
| `applications.csv` | `app_id` | `app_id, name, criticality, tier, owner_ou, notes` | Core enterprise applications (`APP-*`, criticality 1–4) |
| `app_dependencies.csv` | `(from_id, to_id)` | `from_id, to_id, dependency_type` | Directed runtime dependencies (`DEPENDS_ON`) |
| `processes.csv` | `process_id` | `process_id, name, criticality` | Business processes (`PRC-*`) |
| `app_process_map.csv` | `(app_id, process_id)` | `app_id, process_id` | `SUPPORTS` mapping |
| `vendors.csv` | `vendor_id` | `vendor_id, name, service, criticality` | Third-party providers (`VND-*`) |
| `risk_themes.csv` | `theme_id` | `theme_id, name, description, appetite` | Top-level risk taxonomy themes (`RT-*`) |
| `failure_modes.csv` | `fm_id` | `fm_id, theme_id, name, description, keywords, typical_signals` | Failure modes (`FM-*`); never present in signal CSVs |
| `controls.csv` | `control_id` | `control_id, name, control_type, frequency_days, owner_ou` | Preventive & detective safeguards (`CTL-*`) |
| `control_mappings.csv` | `(control_id, target_id, relation)` | `control_id, target_id, relation` | `MITIGATES` and `OPERATES_ON` links |
| `kri_definitions.csv` | `kri_id` | `kri_id, name, unit, direction, amber, red, frequency, monitors` | KRI thresholds and monitored targets |
| `metric_definitions.csv` | `(metric_id, app_id)` | `metric_id, app_id, unit, direction, baseline_mean, baseline_std, min_mad, min_val, max_val` | Telemetry metric specifications |

## 2. Analytical Signal Files (`code/data/synthetic/signals/`)

Every discrete record file (all but hourly telemetry, which has only `ts` and is treated as known when measured) carries both `event_time` (when the event occurred) and `reported_at` (`available_at`, when the organization observed it) to enforce strict bitemporal ingestion without look-ahead leakage.

| File | Primary Key | Key Columns & Generation Logic |
|---|---|---|
| `issues.csv` | `(issue_id, version)` | `opened_at, reported_at, title, description, severity(Low..Critical), status, owner_ou, app_ids, control_ids, due_date, closed_at, category` |
| `operational_risk_events.csv` | `ore_id` | `event_date, reported_at, discovered_at, title, description, event_type, gross_loss_amount, recovery_amount, currency(USD), app_ids, process_ids, status` |
| `incidents.csv` | `(incident_id, version)` | `start_time, end_time, reported_at, title, description, severity(Sev1..Sev4), status, app_ids, vendor_ids, customers_affected, root_cause_category, linked_change_id` |
| `control_tests.csv` | `test_id` | `control_id, test_date, reported_at, period_start, period_end, result(Effective/Partially Effective/Ineffective/Not Tested), sample_size, exceptions, tester_notes` |
| `defects.csv` | `defect_id` | `created_at, reported_at, app_id, component, title, description, priority(P1..P4), status, fixed_in_change_id` |
| `kri_observations.csv` | `obs_id` | `kri_id, period_end, reported_at, value, rag(Green/Amber/Red), commentary` |
| `telemetry_hourly.csv` | `(ts, app_id, metric_id)` | `ts, app_id, metric_id, value, unit` — hourly diurnal + weekend (-25%) curves, 1% missing, isolated spikes |
| `security_alerts.csv` | `alert_id` | `detected_at, reported_at, alert_type, severity, app_id, src_asn, src_ip_range, count_events, status, analyst_note` |
| `customer_complaints.csv` | `complaint_id` | `received_at, reported_at, channel, product, category, text, app_id, resolution_status, resolution_code` (~8% intentionally mislabelled category) |
| `change_events.csv` | `change_id` | `planned_start, actual_start, reported_at, app_id, change_type, title, description, risk_rating, outcome, approved_by_ou` |
| `business_events.csv` | `event_id` | `start_time, end_time, reported_at, event_type, title, description, app_ids, expected_volume_uplift_pct, source` |

## 3. Evaluation Ground Truth

Evaluation scenarios (`SCN-1..SCN-5`) and non-alert noise/decoys (`NL-1..NL-7`) are documented exclusively in `code/data/evaluation/expected_outcomes.yaml` and `code/data/evaluation/scenario_narrative.md` (isolated from `riskweave/` detection/graph/temporal/semantic/explain packages).

## 4. Automated Validation Report Appendix (Seed 42)

- Files & sizes: PASS (telemetry = 4.81 MB, all files < 25 MB)
- Primary key uniqueness: PASS (0 duplicates)
- Foreign key consistency: PASS (0 bad FKs)
- Valid causal timestamps: PASS (0 violations)
- Normal baseline D1–D21: PASS (0 high-severity or Red anomalies)
- Leakage tokens / `FM-` IDs in signals: PASS (0 hits)
- PII / routable IPs: PASS (0 hits)
- Ambiguity & quality signals present: PASS (40h+ APP-CRD gap, delayed incident, D47 SIEM silence)
- Non-triviality check (KRI-01 Red in SCN-1 window): PASS (0 early Red observations)
