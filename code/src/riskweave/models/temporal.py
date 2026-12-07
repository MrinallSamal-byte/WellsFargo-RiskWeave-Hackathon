"""Temporal analytics data contracts (PLAN.md §12, AGENTS.md §4–5)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from riskweave.models.common import RiskWeaveModel, UTCDateTime
from riskweave.models.records import Signal


class DataGap(RiskWeaveModel):
    """Detected missing telemetry or silent feed interval (PLAN.md §12, §13.6)."""

    entity_id: str
    metric_id: str
    start: UTCDateTime
    end: UTCDateTime
    expected_points: int = 0
    missing_points: int = 0
    reason: str = "MISSING_POINTS"


class BaselineBandPoint(RiskWeaveModel):
    """Single timestamped telemetry point paired with baseline band and robust z."""

    ts: UTCDateTime
    value: float | None = None
    median: float | None = None
    mad: float | None = None
    upper: float | None = None
    lower: float | None = None
    z: float | None = None


class EpisodeSummary(RiskWeaveModel):
    """Summary of an AnomalyEpisode or BurstEpisode for chart overlays."""

    episode_id: str
    kind: Literal["ANOMALY", "BURST"]
    metric_or_key: str
    entity_id: str
    start: UTCDateTime
    end: UTCDateTime | None = None
    peak_z: float = 0.0
    direction: str = "up"
    recurrence: int = 0
    status: Literal["OPEN", "CLOSED"] = "OPEN"


class SeriesView(RiskWeaveModel):
    """Full series view consumed by GET /api/timeseries (PLAN.md §21)."""

    metric_id: str
    entity_id: str
    unit: str = ""
    points: list[BaselineBandPoint] = Field(default_factory=list)
    episodes: list[EpisodeSummary] = Field(default_factory=list)
    gaps: list[DataGap] = Field(default_factory=list)


class TemporalResult(RiskWeaveModel):
    """Result returned by TemporalService.update each tick."""

    opened: list[Signal] = Field(default_factory=list)
    extended: list[Signal] = Field(default_factory=list)
    closed: list[Signal] = Field(default_factory=list)
    gaps: list[DataGap] = Field(default_factory=list)
