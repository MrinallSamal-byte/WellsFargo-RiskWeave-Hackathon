"""M0 integration test verifying Pipeline runs cleanly with stub services."""

from __future__ import annotations

from datetime import datetime, timezone

from riskweave.audit.log import InMemoryAuditStub
from riskweave.audit.verify import verify_events
from riskweave.deps import (
    StubDetectionEngine,
    StubGraphService,
    StubIngestService,
    StubInsightBuilder,
    StubQueue,
    StubTemporalService,
)
from riskweave.pipeline import Pipeline


def test_pipeline_runs_tick_with_stubs() -> None:
    audit = InMemoryAuditStub()
    pipeline = Pipeline(
        ingest=StubIngestService(),
        temporal=StubTemporalService(),
        graph=StubGraphService(),
        detection=StubDetectionEngine(),
        explain=StubInsightBuilder(),
        audit=audit,
        queue=StubQueue(),
        config_hash="sha256:stub",
    )
    sim_now = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    summary = pipeline.run_tick(sim_now)
    assert summary.tick == sim_now
    assert summary.ingested_count == 0
    assert summary.config_hash == "sha256:stub"

    events = audit.list_events()
    assert [e.event_type for e in events] == ["TICK_STARTED", "TICK_COMPLETED"]
    verify = verify_events(events)
    assert verify.valid is True
    assert verify.checked == 2
