"""Unit tests for simulation clock, runner, and no look-ahead (T-SIM-01..02, EC-48)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.deps import StubDetectionEngine, StubGraphService, StubInsightBuilder, StubTemporalService
from riskweave.errors import ConflictError
from riskweave.ingest.loader import ArrivalQueue
from riskweave.ingest.service import IngestRepos, IngestService
from riskweave.pipeline import Pipeline
from riskweave.settings import load_rules
from riskweave.sim.clock import SimClock
from riskweave.sim.runner import SimRunner


def test_T_SIM_01_02_step_reset_no_lookahead_and_end_conflict(tmp_path: Path, repo_root: Path) -> None:
    engine = get_engine(tmp_path / "sim.db")
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    rules, _ = load_rules(repo_root / "code" / "config")

    ingest_repos = IngestRepos(
        raw=RawRepo(engine),
        signal=SignalRepo(engine),
        timeseries=TimeseriesRepo(engine),
        reference=ReferenceRepo(engine),
    )
    ingest = IngestService(ingest_repos, audit, rules, config_dir=repo_root / "code" / "config")
    synth_dir = repo_root / "code" / "data" / "synthetic"
    queue = ArrivalQueue(synth_dir, repo_root / "code" / "config")

    pipeline = Pipeline(
        ingest=ingest,
        temporal=StubTemporalService(),
        graph=StubGraphService(),
        detection=StubDetectionEngine(),
        explain=StubInsightBuilder(),
        audit=audit,
        queue=queue,
        config_hash="sha256:test",
    )
    clock = SimClock(
        start=datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 9, 4, 0, 0, tzinfo=timezone.utc),
        step="P1D",
    )
    runner = SimRunner(
        pipeline=pipeline,
        clock=clock,
        engine=engine,
        audit=audit,
        dataset_dir=synth_dir,
        config_dir=repo_root / "code" / "config",
        on_reset=ingest.refresh_reference_cache,
    )

    state0 = runner.reset(seed=42)
    assert state0.tick_count == 0
    summaries = runner.step(2)
    assert len(summaries) == 2
    assert runner.clock.now == datetime(2026, 9, 3, 0, 0, tzinfo=timezone.utc)

    # T-SIM-02: No signal ingested has available_at > clock.now
    all_sigs = ingest_repos.signal.list_window(limit=10000)
    assert len(all_sigs) > 0
    assert all(s.available_at <= runner.clock.now for s in all_sigs)

    # Advance to end then stepping again raises 409 ConflictError (EC-48)
    runner.step(1)
    with pytest.raises(ConflictError):
        runner.step(1)


def test_T_SIM_03_determinism_hash(tmp_path: Path, repo_root: Path) -> None:
    """Two identical runs from clean temporary DBs produce identical determinism hashes."""
    from riskweave.runtime import build_runtime_services, compute_determinism_hash
    from riskweave.settings import Settings

    hashes: list[str] = []
    for run_idx in (1, 2):
        s = Settings(
            _env_file=None,
            DB_PATH=str(tmp_path / f"det_{run_idx}.db"),
            DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
            CONFIG_DIR=str(repo_root / "code" / "config"),
            AUTO_RUN_TO="",
            LLM_PROVIDER="none",
        )
        services = build_runtime_services(settings=s, do_reset=True)
        services["runner"].step(10)
        hashes.append(compute_determinism_hash(services))

    assert len(hashes[0]) == 64
    assert hashes[0] == hashes[1]
