"""Audit trail contracts (PLAN.md §18)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from riskweave.models.common import RiskWeaveModel, UTCDateTime


class AuditEvent(RiskWeaveModel):
    """Immutable hash-chained audit entry (PLAN.md §18)."""

    seq: int
    wall_time: UTCDateTime
    sim_time: UTCDateTime | None = None
    event_type: str
    actor: str = "system"
    object_type: str
    object_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    payload_hash: str
    prev_hash: str
    hash: str


class VerifyResult(RiskWeaveModel):
    """Verification result returned by audit.verify_chain() (PLAN.md §18)."""

    valid: bool
    checked: int
    first_broken_seq: int | None = None
