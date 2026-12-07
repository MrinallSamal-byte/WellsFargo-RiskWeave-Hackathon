"""Domain exceptions mapped cleanly to HTTP error envelopes (CLAUDE.md / PLAN.md §21)."""

from __future__ import annotations

from typing import Any


class RiskWeaveError(Exception):
    """Base domain exception carrying structured error metadata."""

    code: str = "RISKWEAVE_ERROR"
    status_code: int = 500

    def __init__(self, message: str, *, details: dict[str, Any] | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code


class IngestError(RiskWeaveError):
    """Raised when an ingestion batch or CSV file fails file-level validation."""

    code = "INGEST_ERROR"
    status_code = 422


class PayloadTooLargeError(RiskWeaveError):
    """Raised when an upload or JSON batch exceeds configured limits (EC-44)."""

    code = "PAYLOAD_TOO_LARGE"
    status_code = 413


class NotFoundError(RiskWeaveError):
    """Raised when a requested resource does not exist."""

    code = "NOT_FOUND"
    status_code = 404


class ConflictError(RiskWeaveError):
    """Raised on optimistic lock mismatch or invalid state transitions (EC-35, EC-48)."""

    code = "CONFLICT"
    status_code = 409


class ForbiddenError(RiskWeaveError):
    """Raised when an actor lacks permission for the requested operation."""

    code = "FORBIDDEN"
    status_code = 403


class ValidationDomainError(RiskWeaveError):
    """Raised when request arguments fail domain validation."""

    code = "VALIDATION_ERROR"
    status_code = 422


class WarmingUpError(RiskWeaveError):
    """Raised when the background startup replay still holds the simulation lock."""

    code = "WARMING_UP"
    status_code = 503


class FeatureDisabledError(RiskWeaveError):
    """Raised when an optional feature flag is disabled (EC-58)."""

    code = "FEATURE_DISABLED"
    status_code = 404
