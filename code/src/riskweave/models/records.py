"""Canonical ingestion and reference data contracts (PLAN.md §8.1)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from riskweave.models.common import EntityType, RiskWeaveModel, SourceType, UTCDateTime


class RawRecord(RiskWeaveModel):
    """Immutable raw arrival record preserved for audit and replay (PLAN.md §8.1)."""

    raw_id: str
    source_type: SourceType
    source_system: str
    source_record_id: str
    version: int = 1
    payload: dict[str, Any]
    event_time: UTCDateTime
    available_at: UTCDateTime
    ingested_tick: UTCDateTime
    checksum: str
    status: Literal["ACCEPTED", "QUARANTINED", "SUPERSEDED"]
    quarantine_reasons: list[str] = Field(default_factory=list)


class Signal(RiskWeaveModel):
    """Canonical normalized risk/operational signal; latest version wins (PLAN.md §8.1)."""

    signal_id: str
    source_type: SourceType
    source_record_id: str
    version: int = 1
    title: str
    description: str = ""
    category: str | None = None
    severity_raw: str | None = None
    severity: float = Field(ge=0.0, le=1.0)
    status: str | None = None
    event_time: UTCDateTime
    event_end: UTCDateTime | None = None
    available_at: UTCDateTime
    entity_refs: dict[str, list[str]] = Field(default_factory=dict)
    metrics: dict[str, float] = Field(default_factory=dict)
    flags: list[str] = Field(default_factory=list)
    retracted: bool = False


class TimeseriesPoint(RiskWeaveModel):
    """Telemetry observation point kept out of the Knowledge Graph (PLAN.md §8.1)."""

    metric_id: str
    entity_id: str
    ts: UTCDateTime
    value: float | None = None
    unit: str
    available_at: UTCDateTime


class Entity(RiskWeaveModel):
    """Reference enterprise or taxonomy entity (PLAN.md §8.1)."""

    entity_id: str
    entity_type: EntityType
    name: str
    attributes: dict[str, Any] = Field(default_factory=dict)
