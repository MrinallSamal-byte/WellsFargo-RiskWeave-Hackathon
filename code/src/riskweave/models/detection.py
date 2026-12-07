"""Detection, scoring, uncertainty, gates, and state machine contracts (PLAN.md §13)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from riskweave.models.common import HypothesisState, RiskWeaveModel, UTCDateTime


class FeatureContribution(RiskWeaveModel):
    """Single additive term in the log-odds scoring formula (PLAN.md §13.5)."""

    feature: str
    value: float | None = None
    beta: float | None = None
    contribution: float


class ScoreResult(RiskWeaveModel):
    """Pure output of detection.scoring.score (AGENTS.md §5, PLAN.md §13.5)."""

    logit: float
    p_mid: float = Field(ge=0.0, le=1.0)
    features: dict[str, float] = Field(default_factory=dict)
    contributions: list[FeatureContribution] = Field(default_factory=list)
    prior_adj: float = 0.0


class GateResults(RiskWeaveModel):
    """Gates G1–G6 preventing single-event / single-source alerts (PLAN.md §13.7)."""

    G1: bool = False
    G2: bool = False
    G3: bool = False
    G4: bool = False
    G5: bool = False
    G6: bool = False
    reasons: list[str] = Field(default_factory=list)
    acute_event_note: bool = False

    def as_dict(self) -> dict[str, bool]:
        return {
            "G1": self.G1,
            "G2": self.G2,
            "G3": self.G3,
            "G4": self.G4,
            "G5": self.G5,
            "G6": self.G6,
        }

    def all_pass(self) -> bool:
        return self.G1 and self.G2 and self.G3 and self.G4 and self.G5 and self.G6


class UncertaintyReason(RiskWeaveModel):
    """Structured explanation for uncertainty widening or ambiguity (PLAN.md §13.6)."""

    code: str
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class UncertaintyResult(RiskWeaveModel):
    """Optimistic/pessimistic bounds, Beta posterior interval, and questions (PLAN.md §13.6)."""

    p_opt: float = Field(ge=0.0, le=1.0)
    p_pess: float = Field(ge=0.0, le=1.0)
    ci_low: float = Field(ge=0.0, le=1.0)
    ci_high: float = Field(ge=0.0, le=1.0)
    n_eff: float = Field(ge=0.0)
    reasons: list[UncertaintyReason] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class HypothesisSnapshot(RiskWeaveModel):
    """Per-tick snapshot of a hypothesis score, gates, bounds, and state (PLAN.md §13, §20)."""

    hypothesis_id: str
    failure_mode_id: str
    scope_key: str
    scope_entities: list[str] = Field(default_factory=list)
    tick: UTCDateTime
    features: dict[str, float] = Field(default_factory=dict)
    contributions: list[FeatureContribution] = Field(default_factory=list)
    gates: dict[str, bool] = Field(default_factory=dict)
    gate_reasons: list[str] = Field(default_factory=list)
    p_mid: float = Field(ge=0.0, le=1.0)
    p_opt: float = Field(ge=0.0, le=1.0)
    p_pess: float = Field(ge=0.0, le=1.0)
    ci_low: float = Field(ge=0.0, le=1.0)
    ci_high: float = Field(ge=0.0, le=1.0)
    state: HypothesisState
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty_reasons: list[UncertaintyReason] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    recomputed_due_to_late: list[str] = Field(default_factory=list)
    config_hash: str


class StateTransition(RiskWeaveModel):
    """Recorded transition of a hypothesis between recommendation states."""

    hypothesis_id: str
    failure_mode_id: str
    from_state: HypothesisState
    to_state: HypothesisState
    tick: UTCDateTime
    p_mid: float
    p_opt: float
    p_pess: float
    gates: dict[str, bool] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)


class TickResult(RiskWeaveModel):
    """Output of DetectionEngine.run_tick (AGENTS.md §4–5)."""

    snapshots: list[HypothesisSnapshot] = Field(default_factory=list)
    transitions: list[StateTransition] = Field(default_factory=list)
    insights_to_build: list[str] = Field(default_factory=list)
    novel_candidates: list[str] = Field(default_factory=list)
