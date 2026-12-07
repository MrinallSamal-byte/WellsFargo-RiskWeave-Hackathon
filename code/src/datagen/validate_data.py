"""Programmatic Data Review Prompt validator (PLAN.md §26.7, §9.6)."""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from datagen.context import DAY1

FORBIDDEN_CELL_TOKENS = (
    "EMERGING",
    "PRE_OUTAGE",
    "ROOT_CAUSE",
    "scenario",
    "SCN-",
    "ground truth",
    "expected",
    "inject",
    "decoy",
    "noise",
    "signal_strength",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)")
CARD_RE = re.compile(r"\b\d{13,19}\b")
IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _is_test_net_ip(ip: str) -> bool:
    parts = [int(x) for x in ip.split(".")]
    if any(p > 255 for p in parts):
        return False
    return (
        (parts[0] == 192 and parts[1] == 0 and parts[2] == 2)
        or (parts[0] == 198 and parts[1] == 51 and parts[2] == 100)
        or (parts[0] == 203 and parts[1] == 0 and parts[2] == 113)
    )


def _parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@dataclass
class ValidationReport:
    passed: bool
    checks: list[tuple[str, bool, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_markdown(self) -> str:
        lines = ["# Synthetic Data Validation Report", ""]
        lines.append("| Check | Status | Details |")
        lines.append("|---|---|---|")
        for name, ok, detail in self.checks:
            lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")
        if self.errors:
            lines.extend(["", "## Errors", *[f"- {e}" for e in self.errors]])
        return "\n".join(lines) + "\n"


def _scn1_window(data_dir: Path) -> tuple[str, str]:
    """SCN-1 detection window from the sibling evaluation/expected_outcomes.yaml; the 70-day default if absent."""
    exp = data_dir.parent / "evaluation" / "expected_outcomes.yaml"
    if exp.exists():
        import yaml

        doc = yaml.safe_load(exp.read_text(encoding="utf-8")) or {}
        for scn in doc.get("scenarios", []):
            win = scn.get("detection_window") or {}
            if scn.get("id") == "SCN-1" and win.get("earliest") and win.get("latest"):
                return str(win["earliest"]), str(win["latest"])
    return "2026-10-03", "2026-10-09"


def validate_dataset(data_dir: str | Path) -> ValidationReport:
    """Run all PLAN.md §26.7 automated data review checks on generated CSVs."""
    root = Path(data_dir)
    ref_dir = root / "reference"
    sig_dir = root / "signals"
    errors: list[str] = []
    checks: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        checks.append((name, ok, detail))
        if not ok:
            errors.append(f"{name}: {detail}")

    # 1. File size & existence
    required_refs = [
        "org_units.csv", "applications.csv", "app_dependencies.csv", "processes.csv",
        "app_process_map.csv", "vendors.csv", "risk_themes.csv", "failure_modes.csv",
        "controls.csv", "control_mappings.csv", "kri_definitions.csv", "metric_definitions.csv",
    ]
    required_sigs = [
        "issues.csv", "operational_risk_events.csv", "incidents.csv", "control_tests.csv",
        "defects.csv", "kri_observations.csv", "telemetry_hourly.csv", "security_alerts.csv",
        "customer_complaints.csv", "change_events.csv", "business_events.csv",
    ]
    missing = [f for f in required_refs if not (ref_dir / f).exists()] + [
        f for f in required_sigs if not (sig_dir / f).exists()
    ]
    oversized = [
        p.name for p in list(ref_dir.glob("*.csv")) + list(sig_dir.glob("*.csv"))
        if p.stat().st_size > 25 * 1024 * 1024
    ]
    tel_size = (sig_dir / "telemetry_hourly.csv").stat().st_size if (sig_dir / "telemetry_hourly.csv").exists() else 0
    record(
        "Files & sizes",
        not missing and not oversized and tel_size < 10 * 1024 * 1024,
        f"missing={missing}, oversized={oversized}, telemetry={tel_size / 1e6:.2f} MB",
    )

    refs = {f[:-4]: _read_csv(ref_dir / f) for f in required_refs if (ref_dir / f).exists()}
    sigs = {f[:-4]: _read_csv(sig_dir / f) for f in required_sigs if (sig_dir / f).exists()}

    # 2. PK uniqueness
    pk_defs = [
        (refs.get("org_units", []), ("org_unit_id",)),
        (refs.get("applications", []), ("app_id",)),
        (refs.get("processes", []), ("process_id",)),
        (refs.get("vendors", []), ("vendor_id",)),
        (refs.get("risk_themes", []), ("theme_id",)),
        (refs.get("failure_modes", []), ("fm_id",)),
        (refs.get("controls", []), ("control_id",)),
        (refs.get("kri_definitions", []), ("kri_id",)),
        (sigs.get("issues", []), ("issue_id", "version")),
        (sigs.get("operational_risk_events", []), ("ore_id",)),
        (sigs.get("incidents", []), ("incident_id", "version")),
        (sigs.get("control_tests", []), ("test_id",)),
        (sigs.get("defects", []), ("defect_id",)),
        (sigs.get("kri_observations", []), ("obs_id",)),
        (sigs.get("security_alerts", []), ("alert_id",)),
        (sigs.get("customer_complaints", []), ("complaint_id",)),
        (sigs.get("change_events", []), ("change_id",)),
        (sigs.get("business_events", []), ("event_id",)),
    ]
    dup_pks: list[str] = []
    for rows, cols in pk_defs:
        seen: set[tuple[str, ...]] = set()
        for r in rows:
            k = tuple(r[c] for c in cols)
            if not all(k) or k in seen:
                dup_pks.append(f"{cols}:{k}")
            seen.add(k)
    record("Primary key uniqueness", not dup_pks, f"duplicates={len(dup_pks)}")

    # 3. FK consistency
    app_ids = {r["app_id"] for r in refs.get("applications", [])}
    vendor_ids = {r["vendor_id"] for r in refs.get("vendors", [])}
    proc_ids = {r["process_id"] for r in refs.get("processes", [])}
    ctrl_ids = {r["control_id"] for r in refs.get("controls", [])}
    kri_ids = {r["kri_id"] for r in refs.get("kri_definitions", [])}
    ou_ids = {r["org_unit_id"] for r in refs.get("org_units", [])}
    fk_bad: list[str] = []
    for r in sigs.get("issues", []):
        if r["owner_ou"] and r["owner_ou"] not in ou_ids:
            fk_bad.append(f"issue owner {r['owner_ou']}")
        for aid in filter(None, r["app_ids"].split(";")):
            if aid not in app_ids:
                fk_bad.append(f"issue app {aid}")
        for cid in filter(None, r["control_ids"].split(";")):
            if cid not in ctrl_ids:
                fk_bad.append(f"issue ctrl {cid}")
    for r in sigs.get("incidents", []):
        for aid in filter(None, r["app_ids"].split(";")):
            if aid not in app_ids:
                fk_bad.append(f"inc app {aid}")
        for vid in filter(None, r["vendor_ids"].split(";")):
            if vid not in vendor_ids:
                fk_bad.append(f"inc vnd {vid}")
    for r in sigs.get("operational_risk_events", []):
        for pid in filter(None, r["process_ids"].split(";")):
            if pid not in proc_ids:
                fk_bad.append(f"ore proc {pid}")
    for r in sigs.get("control_tests", []):
        if r["control_id"] not in ctrl_ids:
            fk_bad.append(f"ct ctrl {r['control_id']}")
    for r in sigs.get("kri_observations", []):
        if r["kri_id"] not in kri_ids:
            fk_bad.append(f"kri {r['kri_id']}")
    record("Foreign key consistency", not fk_bad, f"bad_fks={fk_bad[:5]}")

    # 4. Timestamps valid & causal
    ts_bad: list[str] = []
    causal_specs = [
        ("issues", "opened_at", "reported_at", False),
        ("operational_risk_events", "event_date", "reported_at", False),
        ("incidents", "start_time", "reported_at", False),
        ("control_tests", "test_date", "reported_at", False),
        ("defects", "created_at", "reported_at", False),
        ("kri_observations", "period_end", "reported_at", False),
        ("security_alerts", "detected_at", "reported_at", False),
        ("customer_complaints", "received_at", "reported_at", False),
        ("change_events", "actual_start", "reported_at", True),
        ("business_events", "start_time", "reported_at", True),
    ]
    for table, ev_col, rep_col, allow_planned in causal_specs:
        for r in sigs.get(table, []):
            try:
                ev = _parse_utc(r[ev_col])
                rep = _parse_utc(r[rep_col])
                if not allow_planned and rep < ev:
                    ts_bad.append(f"{table} {r}: rep < ev")
            except Exception as exc:  # noqa: BLE001
                ts_bad.append(f"{table} parse err: {exc}")
    record("Valid causal timestamps", not ts_bad, f"violations={ts_bad[:5]}")

    # 5. Baseline clean in D1..D21 (no high-sev OREs/Red KRIs/Sev1-2 incidents in D1..D21)
    d21_end = DAY1 + timedelta(days=21)
    base_bad: list[str] = []
    for r in sigs.get("incidents", []):
        if _parse_utc(r["start_time"]) < d21_end and r["severity"] in {"Sev1", "Sev2"}:
            base_bad.append(f"Sev1/2 incident in D1..D21: {r['incident_id']}")
    for r in sigs.get("kri_observations", []):
        if _parse_utc(r["period_end"]) < d21_end and r["rag"] in {"Amber", "Red"}:
            base_bad.append(f"Non-green KRI in D1..D21: {r['obs_id']}")
    record("Normal baseline D1-D21", not base_bad, f"violations={base_bad}")

    # 6. Forbidden tokens & no FM- IDs in signals
    leakage_hits: list[str] = []
    for name, rows in sigs.items():
        if name == "telemetry_hourly":
            continue
        for idx, r in enumerate(rows):
            for col, val in r.items():
                if not val:
                    continue
                if "FM-" in val:
                    leakage_hits.append(f"{name}[{idx}].{col}: FM- id")
                low = val.lower()
                for tok in FORBIDDEN_CELL_TOKENS:
                    if tok.lower() in low:
                        leakage_hits.append(f"{name}[{idx}].{col}: token '{tok}'")
    record("No leakage tokens / FM- IDs in signals", not leakage_hits, f"hits={leakage_hits[:5]}")

    # 7. No PII patterns
    pii_hits: list[str] = []
    for name, rows in sigs.items():
        if name == "telemetry_hourly":
            continue
        for idx, r in enumerate(rows):
            for col, val in r.items():
                if not val:
                    continue
                if EMAIL_RE.search(val) or PHONE_RE.search(val):
                    pii_hits.append(f"{name}[{idx}].{col}: email/phone")
                for m in CARD_RE.findall(val):
                    if _luhn_ok(m):
                        pii_hits.append(f"{name}[{idx}].{col}: Luhn card")
                for ip in IPV4_RE.findall(val):
                    if not _is_test_net_ip(ip):
                        pii_hits.append(f"{name}[{idx}].{col}: non-TEST-NET IP {ip}")
    record("No PII or routable IPs", not pii_hits, f"hits={pii_hits[:5]}")

    # 8. Data-quality / ambiguity features present (missing telemetry gap, late incident, SIEM silence)
    tel_rows = sigs.get("telemetry_hourly", [])
    missing_crd = sum(
        1 for r in tel_rows if r["app_id"] == "APP-CRD" and r["metric_id"] == "token_call_error_pct" and r["value"] == ""
    )
    late_inc = any(
        (_parse_utc(r["reported_at"]) - _parse_utc(r["start_time"])) >= timedelta(days=3)
        for r in sigs.get("incidents", [])
    )
    siem_delayed = sum(
        1
        for r in sigs.get("security_alerts", [])
        if r["detected_at"].startswith("2026-10-17") and (_parse_utc(r["reported_at"]) - _parse_utc(r["detected_at"])) >= timedelta(hours=2)
    )
    record(
        "Ambiguity & quality signals present",
        missing_crd >= 30 and late_inc and siem_delayed >= 1,
        f"missing_crd={missing_crd}, late_inc={late_inc}, siem_delayed={siem_delayed}",
    )

    # 9. Single-threshold solvability check: a red KRI-01 must not reveal SCN-1 inside its detection window.
    # The window moves with --scenario-offsets, so read it from this dataset's expected outcomes when they exist.
    win_lo, win_hi = _scn1_window(Path(data_dir))
    early_red_kris = [
        r for r in sigs.get("kri_observations", [])
        if r["kri_id"] == "KRI-01" and r["rag"] == "Red" and win_lo <= r["period_end"][:10] <= win_hi
    ]
    record(
        "Not trivially solvable by red KRI alone",
        len(early_red_kris) == 0,
        f"KRI-01 red in {win_lo}..{win_hi} count={len(early_red_kris)}",
    )

    return ValidationReport(passed=(len(errors) == 0), checks=checks, errors=errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate synthetic RiskWeave dataset")
    parser.add_argument("data_dir", nargs="?", default="code/data/synthetic")
    args = parser.parse_args(argv)
    report = validate_dataset(args.data_dir)
    print(report.to_markdown())
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
