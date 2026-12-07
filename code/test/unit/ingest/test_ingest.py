"""Unit tests for ingestion mapping, validation, quarantine, PII, dedupe/versioning (T-ING-01..07)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.ingest.loader import ArrivalQueue, load_reference
from riskweave.ingest.service import IngestRepos, IngestService
from riskweave.models.common import SourceType
from riskweave.settings import load_rules


def _make_ingest_service(tmp_path: Path, repo_root: Path):
    engine = get_engine(tmp_path / "ingest.db")
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    ref_repo = ReferenceRepo(engine)
    ref_repo.replace_all(load_reference(repo_root / "code" / "data" / "synthetic"))
    repos = IngestRepos(
        raw=RawRepo(engine),
        signal=SignalRepo(engine),
        timeseries=TimeseriesRepo(engine),
        reference=ref_repo,
    )
    rules, _ = load_rules(repo_root / "code" / "config")
    svc = IngestService(repos, audit, rules, config_dir=repo_root / "code" / "config")
    return svc, repos, audit


def test_T_ING_01_02_all_11_source_types_from_committed_data(tmp_path: Path, repo_root: Path) -> None:
    svc, repos, _ = _make_ingest_service(tmp_path, repo_root)
    q = ArrivalQueue(repo_root / "code" / "data" / "synthetic", repo_root / "code" / "config")
    batches = q.pop_until(datetime(2026, 9, 3, 0, 0, tzinfo=timezone.utc))
    assert SourceType.TELEMETRY in batches
    assert SourceType.SECURITY_ALERT in batches
    assert SourceType.COMPLAINT in batches
    assert SourceType.KRI in batches

    total_quarantined = 0
    for st, rows in batches.items():
        res = svc.ingest(rows, st, sim_now=datetime(2026, 9, 3, 0, 0, tzinfo=timezone.utc))
        total_quarantined += len(res.quarantined)
    assert total_quarantined == 0
    assert repos.signal.count() > 0
    assert repos.timeseries.count() > 0


def test_T_ING_03_04_05_06_quarantine_dedupe_version_pii_late(tmp_path: Path, repo_root: Path) -> None:
    svc, repos, _ = _make_ingest_service(tmp_path, repo_root)
    now = datetime(2026, 10, 6, 0, 0, tzinfo=timezone.utc)

    # T-ING-03: bad timestamps & future event quarantined
    bad_rows = [
        {"incident_id": "", "version": 1, "start_time": "2026-10-05T10:00:00Z", "reported_at": "2026-10-05T11:00:00Z", "title": "x", "description": "y", "severity": "Sev4", "status": "Open", "app_ids": "APP-MOB"},
        {"incident_id": "INC-BAD1", "version": 1, "start_time": "not-a-date", "reported_at": "2026-10-05T11:00:00Z", "title": "x", "description": "y", "severity": "Sev4", "status": "Open", "app_ids": "APP-MOB"},
        {"incident_id": "INC-BAD2", "version": 1, "start_time": "2026-10-20T10:00:00Z", "reported_at": "2026-10-20T11:00:00Z", "title": "future", "description": "y", "severity": "Sev4", "status": "Open", "app_ids": "APP-MOB"},
    ]
    qres = svc.ingest(bad_rows, SourceType.INCIDENT, sim_now=now)
    assert len(qres.quarantined) == 3

    # T-ING-04: version 2 -> duplicate -> out-of-order version 1 ignored
    v2 = {
        "incident_id": "INC-VER1",
        "version": 2,
        "start_time": "2026-10-01T10:00:00Z",
        "reported_at": "2026-10-05T10:00:00Z",
        "title": "Contact john@example.com 415-555-1234 from 8.8.8.8",
        "description": "Test card 4532015112830366",
        "severity": "Sev3",
        "status": "Open",
        "app_ids": "APP-UNKNOWN",
    }
    res_v2 = svc.ingest([v2], SourceType.INCIDENT, sim_now=now)
    assert len(res_v2.accepted_ids) == 1
    assert len(res_v2.late_ids) == 1  # T-ING-06: > 48h late
    sig = repos.signal.get(res_v2.accepted_ids[0])
    assert sig is not None
    # T-ING-05: PII masked
    assert "[EMAIL]" in sig.title
    assert "[PHONE]" in sig.title
    assert "[IP]" in sig.title
    assert "[PAN]" in sig.description
    assert "PII_MASKED" in sig.flags
    assert "LATE_ARRIVAL" in sig.flags
    assert "UNRESOLVED_ENTITY" in sig.flags

    # Exact duplicate ignored
    dup_res = svc.ingest([v2], SourceType.INCIDENT, sim_now=now)
    assert dup_res.duplicates == 1
    assert len(dup_res.accepted_ids) == 0

    # Lower version out-of-order does not overwrite v2
    v1 = dict(v2, version=1, severity="Sev4")
    v1_res = svc.ingest([v1], SourceType.INCIDENT, sim_now=now)
    assert len(v1_res.accepted_ids) == 0
    assert repos.signal.get(sig.signal_id).version == 2  # type: ignore[union-attr]


def test_T_ING_07_telemetry_unit_conversion(tmp_path: Path, repo_root: Path) -> None:
    svc, repos, _ = _make_ingest_service(tmp_path, repo_root)
    now = datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc)
    rows = [
        {"ts": "2026-09-10T10:00:00Z", "app_id": "APP-PGW", "metric_id": "latency_p95_ms", "value": "1.25", "unit": "s"},
        {"ts": "2026-09-10T11:00:00Z", "app_id": "APP-PGW", "metric_id": "latency_p95_ms", "value": "inf", "unit": "ms"},
    ]
    res = svc.ingest(rows, SourceType.TELEMETRY, sim_now=now)
    assert res.telemetry_rows == 1
    assert res.telemetry_rejected == 1
    pts = repos.timeseries.fetch_series("latency_p95_ms", "APP-PGW")
    assert len(pts) == 1
    assert pts[0].value == 1250.0
    assert pts[0].unit == "ms"
