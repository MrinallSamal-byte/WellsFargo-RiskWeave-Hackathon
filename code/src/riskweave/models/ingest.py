"""Ingestion service result contracts (AGENTS.md §4–5, PLAN.md §10)."""

from __future__ import annotations

from pydantic import Field

from riskweave.models.common import RiskWeaveModel, SourceType


class QuarantineItem(RiskWeaveModel):
    """Details of a single quarantined record."""

    source_record_id: str | None = None
    source_type: SourceType | str
    raw_id: str | None = None
    reasons: list[str] = Field(default_factory=list)


class IngestResult(RiskWeaveModel):
    """Summary returned by IngestService.ingest for downstream pipeline stages."""

    accepted_ids: list[str] = Field(default_factory=list)
    changed_ids: list[str] = Field(default_factory=list)
    quarantined: list[QuarantineItem] = Field(default_factory=list)
    duplicates: int = 0
    touched_series: set[tuple[str, str]] = Field(default_factory=set)
    late_ids: list[str] = Field(default_factory=list)
    telemetry_rows: int = 0
    telemetry_rejected: int = 0
