"""Stub and dependency wiring helpers for RiskWeave (AGENTS.md §5)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from riskweave.models import (
    GraphDelta,
    IngestResult,
    SourceType,
    TemporalResult,
    TickResult,
)


class StubQueue:
    """Empty arrival queue used in M0 stub wiring."""

    def pop_until(self, t: datetime) -> dict[SourceType, list[dict[str, Any]]]:
        return {}


class StubIngestService:
    """Stub ingest service returning empty IngestResult."""

    def ingest(
        self,
        records: list[dict[str, Any]],
        source_type: SourceType,
        *,
        sim_now: datetime,
    ) -> IngestResult:
        return IngestResult()


class StubTemporalService:
    """Stub temporal service returning empty TemporalResult."""

    def update(self, touched_series: set[tuple[str, str]], sim_now: datetime) -> TemporalResult:
        return TemporalResult()


class StubGraphService:
    """Stub graph service returning empty GraphDelta."""

    def apply(
        self,
        signal_ids: list[str],
        sim_now: datetime,
        recompute_from: datetime | None = None,
    ) -> GraphDelta:
        return GraphDelta()


class StubDetectionEngine:
    """Stub detection engine returning empty TickResult."""

    def run_tick(
        self,
        sim_now: datetime,
        delta: GraphDelta,
        temporal: TemporalResult,
        *,
        late_ids: list[str] | None = None,
    ) -> TickResult:
        return TickResult()


class StubInsightBuilder:
    """Stub insight builder returning None."""

    def build(self, hypothesis_id: str, sim_now: datetime) -> None:
        return None


@dataclass
class AppContainer:
    """Application runtime dependency container stored on app.state.container."""

    settings: Any
    rules: dict[str, Any]
    config_hash: str
    config_warnings: list[str]
    warming_up: bool = False
    sim_now: datetime | None = None
    runner: Any = None
    audit: Any = None
    engine: Any = None
    services: dict[str, Any] | None = None
