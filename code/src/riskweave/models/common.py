"""Shared enums, UTC datetime validators, and base model configuration (PLAN.md §8.1)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, PlainSerializer


def ensure_utc(value: Any) -> datetime:
    """Parse ISO strings or convert naive datetimes into timezone-aware UTC datetimes."""
    if isinstance(value, str):
        normalized = value.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.fromisoformat(normalized)
    elif isinstance(value, datetime):
        dt = value
    else:
        raise TypeError(f"Expected datetime or ISO string, got {type(value)!r}")
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def serialize_utc(dt: datetime) -> str:
    """Format a UTC datetime consistently as ISO-8601 with trailing Z."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


UTCDateTime = Annotated[
    datetime,
    BeforeValidator(ensure_utc),
    PlainSerializer(serialize_utc, return_type=str, when_used="json"),
]


class RiskWeaveModel(BaseModel):
    """Base pydantic contract enforcing extra='forbid' per PLAN.md §8.1."""

    model_config = ConfigDict(extra="forbid", frozen=False, populate_by_name=True)


class SourceType(StrEnum):
    """Supported analytical and derived signal artifact types (PLAN.md §8.1)."""

    ISSUE = "ISSUE"
    ORE = "ORE"
    INCIDENT = "INCIDENT"
    CONTROL_TEST = "CONTROL_TEST"
    DEFECT = "DEFECT"
    KRI = "KRI"
    SECURITY_ALERT = "SECURITY_ALERT"
    COMPLAINT = "COMPLAINT"
    CHANGE = "CHANGE"
    BUSINESS_EVENT = "BUSINESS_EVENT"
    TELEMETRY = "TELEMETRY"
    ANOMALY_EPISODE = "ANOMALY_EPISODE"
    BURST_EPISODE = "BURST_EPISODE"


class EntityType(StrEnum):
    """Reference and stub entity node types in the Knowledge Graph (PLAN.md §8.2)."""

    RISK_THEME = "RiskTheme"
    FAILURE_MODE = "FailureMode"
    CONTROL = "Control"
    KRI_DEFINITION = "KRIDefinition"
    APPLICATION = "Application"
    PROCESS = "Process"
    ORG_UNIT = "OrgUnit"
    VENDOR = "Vendor"
    UNRESOLVED = "Unresolved"


class RawStatus(StrEnum):
    """Lifecycle status of an ingested RawRecord."""

    ACCEPTED = "ACCEPTED"
    QUARANTINED = "QUARANTINED"
    SUPERSEDED = "SUPERSEDED"


class HypothesisState(StrEnum):
    """Detection engine hypothesis recommendation states (PLAN.md §13.8)."""

    NONE = "NONE"
    WATCH = "WATCH"
    EMERGING = "EMERGING"
    NEEDS_INVESTIGATION = "NEEDS_INVESTIGATION"
    NOVEL_CANDIDATE = "NOVEL_CANDIDATE"
    RESOLVING = "RESOLVING"
    CLOSED = "CLOSED"


class ReviewStatus(StrEnum):
    """Human review status attached to an Insight (PLAN.md §15.1, §17)."""

    UNREVIEWED = "UNREVIEWED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    IN_INVESTIGATION = "IN_INVESTIGATION"
    ESCALATED = "ESCALATED"
    DISMISSED = "DISMISSED"
    CONFIRMED = "CONFIRMED"


class ReviewActionType(StrEnum):
    """Allowed reviewer workflow actions (PLAN.md §17)."""

    ACKNOWLEDGE = "ACKNOWLEDGE"
    START_INVESTIGATION = "START_INVESTIGATION"
    REQUEST_INFO = "REQUEST_INFO"
    CHALLENGE_EVIDENCE = "CHALLENGE_EVIDENCE"
    ADD_NOTE = "ADD_NOTE"
    ESCALATE = "ESCALATE"
    APPROVE_ESCALATION = "APPROVE_ESCALATION"
    DISMISS = "DISMISS"
    CONFIRM = "CONFIRM"
    REOPEN = "REOPEN"
    PROMOTE_TO_TAXONOMY = "PROMOTE_TO_TAXONOMY"


class ActorRole(StrEnum):
    """Demo-grade authorization roles (PLAN.md §17, §24)."""

    ANALYST = "analyst"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class DismissReasonCode(StrEnum):
    """Required structured dismissal reasons (PLAN.md §17)."""

    NOT_A_RISK = "NOT_A_RISK"
    EXPLAINED_BY_KNOWN_EVENT = "EXPLAINED_BY_KNOWN_EVENT"
    DUPLICATE = "DUPLICATE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    OTHER = "OTHER"


class InsightKind(StrEnum):
    """Whether an insight maps to a taxonomy failure mode or a novel cluster."""

    KNOWN_FAILURE_MODE = "KNOWN_FAILURE_MODE"
    NOVEL_PATTERN = "NOVEL_PATTERN"
