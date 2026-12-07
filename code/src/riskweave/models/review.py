"""Reviewer workflow contracts (PLAN.md §17)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from riskweave.models.common import (
    ActorRole,
    ReviewActionType,
    RiskWeaveModel,
    UTCDateTime,
)


class ReviewActionRequest(RiskWeaveModel):
    """Request body for POST /api/insights/{id}/actions (PLAN.md §21)."""

    action: ReviewActionType
    reason_code: str | None = None
    reason_text: str | None = None
    evidence_id: str | None = None
    expected_version: int | None = None
    assignee: str | None = None


class ReviewAction(RiskWeaveModel):
    """Persisted reviewer action record (PLAN.md §17, §20)."""

    action_id: str
    insight_id: str
    insight_version: int
    actor: str
    role: ActorRole
    action: ReviewActionType
    reason_code: str | None = None
    reason_text: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    wall_time: UTCDateTime
    sim_time: UTCDateTime
