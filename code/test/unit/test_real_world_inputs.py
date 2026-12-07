"""Messy feeds and live submissions must be set aside or accepted, never crash or vanish (T-RW-IN-01..09)."""

from __future__ import annotations

import csv
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.detection.evidence import WeightedEvidence
from riskweave.detection.features import compute_features
from riskweave.ingest.loader import load_reference
from riskweave.ingest.service import IngestRepos, IngestService
from riskweave.main import create_app
from riskweave.models.common import SourceType
from riskweave.models.graph import LinkInfo
from riskweave.models.records import Signal
from riskweave.settings import Settings, load_rules

NOW = datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc)


def _service(tmp_path: Path, repo_root: Path):
    engine = get_engine(tmp_path / "in.db")
    create_all(engine)
    references = ReferenceRepo(engine)
    references.replace_all(load_reference(repo_root / "code" / "data" / "synthetic"))
    repos = IngestRepos(
        raw=RawRepo(engine), signal=SignalRepo(engine), timeseries=TimeseriesRepo(engine), reference=references
    )
    rules, _ = load_rules(repo_root / "code" / "config")
    return IngestService(repos, SQLiteAuditLog(engine), rules, config_dir=repo_root / "code" / "config"), repos


def _issue(record_id: str, **changes: object) -> dict:
    row = {
        "issue_id": record_id, "title": "Login failures rising", "description": "Repeated failed logins",
        "severity": "High", "status": "Open", "app_ids": "APP-PGW",
        "opened_at": "2026-09-09T00:00:00Z", "reported_at": "2026-09-09T00:00:00Z",
    }
    return {**row, **changes}


def _reading(**changes: object) -> dict:
    row = {"ts": "2026-09-10T10:00:00Z", "app_id": "APP-PGW", "metric_id": "latency_p95_ms", "value": "200", "unit": "ms"}
    return {**row, **changes}


def test_T_RW_IN_01_reference_files_with_byte_order_mark_load(tmp_path: Path, repo_root: Path) -> None:
    source = repo_root / "code" / "data" / "synthetic" / "reference"
    target = tmp_path / "data" / "reference"
    shutil.copytree(source, target)
    for path in target.glob("*.csv"):
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert {e.entity_id for e in load_reference(tmp_path / "data")} == {
        e.entity_id for e in load_reference(repo_root / "code" / "data" / "synthetic")
    }


def test_T_RW_IN_02_every_iso_spelling_of_a_telemetry_time_is_read(tmp_path: Path, repo_root: Path) -> None:
    svc, _ = _service(tmp_path, repo_root)
    stamps = [
        "2026-09-10T01:00:00Z", "2026-09-10T02:00:00.500Z", "2026-09-10 03:00:00+00:00",
        "2026-09-10T04:00:00", "2026-09-10T10:30:00+05:30",
    ]
    result = svc.ingest([_reading(ts=s) for s in stamps], SourceType.TELEMETRY, sim_now=NOW)
    assert (result.telemetry_rows, result.telemetry_rejected) == (5, 0)


def test_T_RW_IN_03_broken_telemetry_is_set_aside_even_when_repeated(tmp_path: Path, repo_root: Path) -> None:
    svc, repos = _service(tmp_path, repo_root)
    broken = [_reading(ts="yesterday"), _reading(ts="yesterday"), {}, {"zzz": 1}, _reading(app_id={"a": 1})]
    for _ in range(2):  # the same broken rows delivered again must not raise
        result = svc.ingest(broken, SourceType.TELEMETRY, sim_now=NOW)
        assert result.telemetry_rows == 0
        assert len(result.quarantined) == len(broken)
    assert repos.raw.list_quarantined(limit=50)


def test_T_RW_IN_04_declared_unit_is_trusted(tmp_path: Path, repo_root: Path) -> None:
    svc, repos = _service(tmp_path, repo_root)
    svc.ingest([_reading(value="3.0", unit="ms")], SourceType.TELEMETRY, sim_now=NOW)
    assert [p.value for p in repos.timeseries.fetch_series("latency_p95_ms", "APP-PGW")] == [3.0]


def test_T_RW_IN_05_one_unreadable_record_does_not_stop_the_batch(tmp_path: Path, repo_root: Path) -> None:
    svc, _ = _service(tmp_path, repo_root)
    rows = [_issue("G-1"), _issue("B-1", version=10**30), {**_issue("B-2"), None: ["spilled"]}, _issue("G-2")]
    result = svc.ingest(rows, SourceType.ISSUE, sim_now=NOW)
    assert len(result.accepted_ids) == 2
    reasons = [r for item in result.quarantined for r in item.reasons]
    assert "MALFORMED_ROW_EXTRA_CELLS" in reasons
    assert any(r.startswith("PROCESSING_ERROR") for r in reasons)


def test_T_RW_IN_06_corrected_resend_is_accepted_and_lists_link(tmp_path: Path, repo_root: Path) -> None:
    svc, repos = _service(tmp_path, repo_root)
    first = svc.ingest([_issue("R-1", opened_at="31/02/2026")], SourceType.ISSUE, sim_now=NOW)
    assert first.quarantined and not first.accepted_ids
    fixed = svc.ingest([_issue("R-1", app_ids=["APP-PGW"])], SourceType.ISSUE, sim_now=NOW)
    assert len(fixed.accepted_ids) == 1
    stored = repos.signal.get_many(fixed.accepted_ids)[fixed.accepted_ids[0]]
    assert stored.entity_refs["application"] == ["APP-PGW"]


def test_T_RW_IN_07_a_capped_query_keeps_the_newest_records(tmp_path: Path, repo_root: Path) -> None:
    svc, repos = _service(tmp_path, repo_root)
    rows = [_issue(f"N-{i}", opened_at=f"2026-09-0{i}T00:00:00Z", reported_at=f"2026-09-0{i}T00:00:00Z") for i in range(1, 8)]
    svc.ingest(rows, SourceType.ISSUE, sim_now=NOW)
    assert [s.source_record_id for s in repos.signal.list_window(limit=3)] == ["N-5", "N-6", "N-7"]
    assert len(repos.signal.list_window()) == 7


def test_T_RW_IN_08_a_burst_of_records_in_evidence_is_not_a_second_source(repo_root: Path) -> None:
    rules, _ = load_rules(repo_root / "code" / "config")

    def item(signal_id: str, source: SourceType, flags: list[str]) -> WeightedEvidence:
        sig = Signal(
            signal_id=signal_id, source_type=source, source_record_id=signal_id, version=1, title="t", description="d",
            severity=0.6, event_time=NOW - timedelta(days=1), available_at=NOW, flags=flags,
        )
        return WeightedEvidence(
            signal=sig, link=LinkInfo(confidence=0.9), weight=0.4, severity_term=0.6, link_term=0.9,
            reliability_term=0.8, decay_term=1.0, explained_term=1.0, disputed_term=1.0, iso_term=1.0, explained_conf=0.0,
        )

    alerts = [item(f"A{i}", SourceType.SECURITY_ALERT, ["src_sys:siem"]) for i in range(3)]
    burst = item("B1", SourceType.BURST_EPISODE, ["src_sys:temporal", "burst_source:SECURITY_ALERT"])
    result = compute_features(weighted_items=[*alerts, burst], counter_items=[], sim_now=NOW, rules=rules)
    assert result.n_types == 1
    assert result.features["f_div"] == 0.0
    assert result.features["f_indep"] == 0.0


def test_T_RW_IN_09_uploaded_records_reach_the_graph(tmp_path: Path, repo_root: Path) -> None:
    settings = Settings(
        _env_file=None, DB_PATH=str(tmp_path / "up.db"), DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"), AUTO_RUN_TO="", LLM_PROVIDER="none",
    )
    row = _issue("UP-1", opened_at="2026-09-01T00:00:00Z", reported_at="2026-09-01T00:00:00Z")
    path = tmp_path / "export.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:  # as Excel saves it
        writer = csv.DictWriter(fh, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        assert client.post("/api/sim/step", json={"ticks": 2}).status_code == 200
        reply = client.post(
            "/api/ingest/upload", data={"source_type": "ISSUE"}, files={"file": ("x.csv", path.read_bytes(), "text/csv")}
        )
        assert reply.status_code == 200 and reply.json()["accepted"] == 1
        signal_id = reply.json()["accepted_ids"][0]
        assert signal_id in app.state.container.services["store"].g
        assert client.post("/api/sim/step", json={"ticks": 1}).status_code == 200
        assert client.get("/api/audit/verify").json()["valid"] is True
        assert client.get("/api/ingest/quarantine?limit=-1").status_code == 422


def test_T_RW_IN_10_real_world_hygiene_aliases_dates_currency_and_pii(tmp_path: Path, repo_root: Path) -> None:
    svc, repos = _service(tmp_path, repo_root)

    # Display names, lowercase IDs, semicolon delimiter, formatted card PAN/SSN, slash date, complaint NO_FAULT_FOUND
    iss_res = svc.ingest(
        [
            _issue(
                "RW-CLEAN-1",
                app_ids="Mobile Banking App; app-pgw",
                opened_at="2026/09/09 10:15:00",
                reported_at="09-Sep-2026 12:00:00",
                description="Card 4532-0151-1283-0366? Actually test valid 4532-0151-1128-3036 and SSN 123-45-6789",
            )
        ],
        SourceType.ISSUE,
        sim_now=NOW,
    )
    # 4532015112830366 is Luhn-valid -> 4532-0151-1283-0366
    iss_luhn = svc.ingest(
        [
            _issue(
                "RW-CLEAN-2",
                app_ids="Mobile Banking App",
                description="Formatted PAN 4532-0151-1283-0366 and SSN 123-45-6789",
            )
        ],
        SourceType.ISSUE,
        sim_now=NOW,
    )
    assert len(iss_res.accepted_ids) == 1
    sig1 = repos.signal.get(iss_res.accepted_ids[0])
    assert sig1 is not None
    assert sig1.entity_refs["application"] == ["APP-MOB", "APP-PGW"]
    assert "UNRESOLVED_ENTITY" not in sig1.flags
    assert "PII_MASKED" in sig1.flags
    assert "[SSN]" in sig1.description

    assert len(iss_luhn.accepted_ids) == 1
    sig2 = repos.signal.get(iss_luhn.accepted_ids[0])
    assert sig2 is not None
    assert "[PAN]" in sig2.description
    assert "[SSN]" in sig2.description

    # Retracted complaint NO_FAULT_FOUND must not emit spurious UNKNOWN_SEVERITY
    cmp_res = svc.ingest(
        [
            {
                "complaint_id": "CMP-NFF-1",
                "received_at": "2026-09-09T10:00:00Z",
                "reported_at": "2026-09-09T10:05:00Z",
                "channel": "app",
                "product": "P2P",
                "category": "transfer",
                "text": "User forgot password",
                "app_id": "APP-MOB",
                "resolution_code": "NO_FAULT_FOUND",
            }
        ],
        SourceType.COMPLAINT,
        sim_now=NOW,
    )
    assert len(cmp_res.accepted_ids) == 1
    cmp_sig = repos.signal.get(cmp_res.accepted_ids[0])
    assert cmp_sig is not None
    assert cmp_sig.retracted is True
    assert "UNKNOWN_SEVERITY" not in cmp_sig.flags

    # Currency formatting on ORE gross_loss_amount + telemetry pct clamping
    ore_res = svc.ingest(
        [
            {
                "ore_id": "ORE-FMT-1",
                "event_date": "2026-09-08T09:00:00Z",
                "discovered_at": "2026-09-09T09:00:00Z",
                "title": "Wire settlement fee adjustment",
                "description": "Fee reversal recorded in ledger",
                "gross_loss_amount": "$12,500.50",
                "app_ids": "APP-LDG",
            }
        ],
        SourceType.ORE,
        sim_now=NOW,
    )
    assert len(ore_res.accepted_ids) == 1
    ore_sig = repos.signal.get(ore_res.accepted_ids[0])
    assert ore_sig is not None and ore_sig.metrics["gross_loss_amount"] == 12500.5

    ts_res = svc.ingest(
        [{"ts": "2026-09-10T09:00:00Z", "app_id": "APP-PGW", "metric_id": "db_pool_utilization_pct", "value": "100.65", "unit": "pct"}],
        SourceType.TELEMETRY,
        sim_now=NOW,
    )
    assert ts_res.telemetry_rows == 1
    assert repos.timeseries.fetch_series("db_pool_utilization_pct", "APP-PGW")[0].value == 100.0


def test_T_RW_IN_11_csv_upload_skips_blank_rows_and_exposes_quality_summary(tmp_path: Path, repo_root: Path) -> None:
    settings = Settings(
        _env_file=None, DB_PATH=str(tmp_path / "hyg.db"), DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"), AUTO_RUN_TO="", LLM_PROVIDER="none",
    )
    # CSV with leading/trailing whitespace headers, cp1252 typography, and trailing blank lines
    csv_text = (
        " issue_id , title , description , severity , status , app_ids , opened_at , reported_at \n"
        'ISS-CP-1,Card \u201ctimeout\u201d on portal,Slow gateway response,High,Open,Mobile Banking App,2026-09-01T00:00:00Z,2026-09-01T01:00:00Z\n'
        " , , , , , , , \n"
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        assert client.post("/api/sim/step", json={"ticks": 2}).status_code == 200
        reply = client.post(
            "/api/ingest/upload",
            data={"source_type": "ISSUE"},
            files={"file": ("dirty.csv", csv_text.encode("cp1252"), "text/csv")},
        )
        assert reply.status_code == 200
        body = reply.json()
        assert body["accepted"] == 1
        assert body["quarantined"] == []
        dh = client.get("/api/data-health").json()
        assert "quality_summary" in dh
        assert dh["quality_summary"]["clean_rate_pct"] >= 0.0

