"""Simulation clock and tick summary contracts (PLAN.md §19, AGENTS.md §5)."""

from __future__ import annotations

from pydantic import Field

from riskweave.models.common import RiskWeaveModel, UTCDateTime
from riskweave.models.detection import StateTransition


class TickSummary(RiskWeaveModel):
    """Summary returned after processing a single simulation tick (PLAN.md §5.2)."""

    tick: UTCDateTime
    ingested_count: int = 0
    quarantined_count: int = 0
    duplicates_count: int = 0
    telemetry_rows: int = 0
    episodes_opened: int = 0
    episodes_closed: int = 0
    edges_created: int = 0
    edges_updated: int = 0
    hypotheses_scored: int = 0
    transitions: list[StateTransition] = Field(default_factory=list)
    insights_updated: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    config_hash: str = ""


class SimState(RiskWeaveModel):
    """Current simulation state returned by GET /api/sim/state."""

    start: UTCDateTime
    end: UTCDateTime
    step: str
    now: UTCDateTime
    dataset: str = "synthetic"
    seed: int = 42
    status: str = "IDLE"
    warming_up: bool = False
    tick_count: int = 0
