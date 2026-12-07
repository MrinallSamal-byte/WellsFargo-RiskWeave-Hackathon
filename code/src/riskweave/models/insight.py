"""Insight JSON contract and explainability payloads (PLAN.md §15.1–15.5, §36.3)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from riskweave.models.common import (
    HypothesisState,
    InsightKind,
    ReviewStatus,
    RiskWeaveModel,
    SourceType,
    UTCDateTime,
)
from riskweave.models.detection import FeatureContribution, UncertaintyReason


class RiskThemeRef(RiskWeaveModel):
    """Reference to a taxonomy RiskTheme."""

    id: str
    name: str


class FailureModeRef(RiskWeaveModel):
    """Reference to a taxonomy FailureMode and its parent theme."""

    id: str
    name: str
    risk_theme: RiskThemeRef | None = None


class RelatedFailureMode(RiskWeaveModel):
    """Competing/contributing failure mode sharing evidence (PLAN.md §13.9)."""

    id: str
    name: str = ""
    p: float = Field(ge=0.0, le=1.0)
    shared_evidence_ratio: float = Field(ge=0.0, le=1.0)


class AffectedEntity(RiskWeaveModel):
    """Entity impacted by or involved in an insight."""

    id: str
    type: str
    name: str = ""
    role: str = "affected"
    weight: float = 0.0


class ConfidenceSummary(RiskWeaveModel):
    """Point estimate, optimistic/pessimistic bounds, and 80% Beta interval."""

    p_mid: float = Field(ge=0.0, le=1.0)
    p_opt: float = Field(ge=0.0, le=1.0)
    p_pess: float = Field(ge=0.0, le=1.0)
    interval_80: list[float] = Field(min_length=2, max_length=2)
    label: str


class InsightTiming(RiskWeaveModel):
    """Key timestamps for temporal emergence verification (PLAN.md §15.1)."""

    first_signal_at: UTCDateTime
    watch_since: UTCDateTime | None = None
    became_significant_at: UTCDateTime | None = None
    as_of: UTCDateTime


class TemporalPatternItem(RiskWeaveModel):
    """Human-readable temporal pattern descriptor derived from temporal analytics."""

    type: str
    text: str
    evidence: list[str] = Field(default_factory=list)


class EvidenceItemLink(RiskWeaveModel):
    """Link provenance breakdown stored inside InsightEvidenceItem."""

    confidence: float = Field(ge=0.0, le=1.0)
    explicit: float = 0.0
    semantic: float = 0.0
    graph: float = 0.0
    path: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)


class InsightEvidenceItem(RiskWeaveModel):
    """Supporting evidence row attached to an Insight (PLAN.md §15.1)."""

    signal_id: str
    source_type: SourceType
    source_record_id: str
    title: str
    event_time: UTCDateTime
    available_at: UTCDateTime
    weight: float
    share: float
    loo_delta_p: float | None = None
    link: EvidenceItemLink
    flags: list[str] = Field(default_factory=list)
    disputed: bool = False
    severity: float = 0.0


class CounterEvidenceItem(RiskWeaveModel):
    """Counter-evidence or contradiction item surfaced in an Insight."""

    signal_id: str | None = None
    reason: str
    weight: float = Field(ge=0.0)
    counter_type: str = ""


class GraphPathSummary(RiskWeaveModel):
    """Highlighted path connecting an evidence signal to a failure mode or entity."""

    from_id: str = Field(alias="from")
    to: str
    nodes: list[str] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    score: float = 0.0


class ScenarioMatch(RiskWeaveModel):
    """Explanatory match against a domain scenario signature (PLAN.md §13.10)."""

    pattern: str
    score: float = Field(ge=0.0, le=1.0)


class NarrativePayload(RiskWeaveModel):
    """Deterministic template or validated LLM narrative (PLAN.md §15.1, §16)."""

    text: str
    key_points: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    source: Literal["template", "llm"] = "template"
    model: str | None = None
    prompt_version: str | None = None
    validated: bool = True


class NovelPatternMeta(RiskWeaveModel):
    """Additional characterisation metadata for NOVEL_PATTERN insights (PLAN.md §14)."""

    keywords: list[str] = Field(default_factory=list)
    closest_failure_mode: str | None = None
    closest_similarity: float = 0.0
    suggested_theme: RiskThemeRef | None = None
    suggested_label: str = ""
    ai_suggested_label: str | None = None


class Insight(RiskWeaveModel):
    """Primary human-reviewable emerging-risk insight contract (PLAN.md §15.1)."""

    insight_id: str
    version: int = Field(ge=1)
    hypothesis_id: str
    kind: InsightKind
    state: HypothesisState
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    title: str
    failure_mode: FailureModeRef | None = None
    related_failure_modes: list[RelatedFailureMode] = Field(default_factory=list)
    affected_entities: list[AffectedEntity] = Field(default_factory=list)
    confidence: ConfidenceSummary
    timing: InsightTiming
    temporal_patterns: list[TemporalPatternItem] = Field(default_factory=list)
    feature_contributions: list[FeatureContribution] = Field(default_factory=list)
    gates: dict[str, bool] = Field(default_factory=dict)
    evidence: list[InsightEvidenceItem] = Field(default_factory=list)
    counter_evidence: list[CounterEvidenceItem] = Field(default_factory=list)
    uncertainty_reasons: list[UncertaintyReason] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    recommended_investigation_steps: list[str] = Field(default_factory=list)
    graph_paths: list[GraphPathSummary] = Field(default_factory=list)
    scenario_match: ScenarioMatch | None = None
    narrative: NarrativePayload
    novel_meta: NovelPatternMeta | None = None
    config_hash: str
    engine_version: str = "1.0.0"
    disclaimer: str = "Decision support only. A risk professional must review before any action."

    # Optional additive real-world feature pack fields (PLAN.md §36.3)
    exposure: dict[str, Any] | None = None
    trajectory: dict[str, Any] | None = None
    control_recommendations: list[dict[str, Any]] | None = None
    routing: dict[str, Any] | None = None
    sla: dict[str, Any] | None = None
    tasks_summary: dict[str, Any] | None = None
    similar_cases: list[dict[str, Any]] | None = None
    suppression: dict[str, Any] | None = None


class TimelineSwimlaneMarker(RiskWeaveModel):
    """Single evidence marker on an insight timeline swimlane."""

    signal_id: str
    source_type: SourceType
    source_record_id: str
    title: str
    event_time: UTCDateTime
    available_at: UTCDateTime
    weight: float
    severity: float
    flags: list[str] = Field(default_factory=list)
    disputed: bool = False
    retracted: bool = False
    late_delay_days: float = 0.0


class TimelineScorePoint(RiskWeaveModel):
    """Per-tick probability curve point for timeline charts."""

    tick: UTCDateTime
    p_mid: float
    p_opt: float
    p_pess: float
    ci_low: float
    ci_high: float
    state: HypothesisState


class TimelineBand(RiskWeaveModel):
    """Shaded band on timeline (recovery, data gap, business event)."""

    kind: Literal["RECOVERY", "DATA_GAP", "BUSINESS_EVENT", "EXPECTED_WINDOW"]
    label: str
    start: UTCDateTime
    end: UTCDateTime


class TimelineTransitionMarker(RiskWeaveModel):
    """State transition marker on the score curve."""

    tick: UTCDateTime
    from_state: HypothesisState
    to_state: HypothesisState


class TimelinePayload(RiskWeaveModel):
    """Payload returned by GET /api/insights/{id}/timeline (PLAN.md §15.2)."""

    insight_id: str
    thresholds: dict[str, float] = Field(default_factory=dict)
    became_significant_at: UTCDateTime | None = None
    markers: list[TimelineSwimlaneMarker] = Field(default_factory=list)
    score_curve: list[TimelineScorePoint] = Field(default_factory=list)
    transitions: list[TimelineTransitionMarker] = Field(default_factory=list)
    bands: list[TimelineBand] = Field(default_factory=list)


class SensitivityItem(RiskWeaveModel):
    """Leave-one-out impact for a single evidence item or source type."""

    key: str
    label: str
    p_without: float
    delta_p: float
    state_without: HypothesisState


class SensitivityPayload(RiskWeaveModel):
    """Payload returned by GET /api/insights/{id}/sensitivity (PLAN.md §15.5)."""

    insight_id: str
    baseline_p_mid: float
    baseline_state: HypothesisState
    robustness_summary: str
    by_evidence: list[SensitivityItem] = Field(default_factory=list)
    by_source_type: list[SensitivityItem] = Field(default_factory=list)


class CytoscapeGraph(RiskWeaveModel):
    """Cytoscape JSON graph payload (AGENTS.md §5, PLAN.md §15.3)."""

    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    highlighted_paths: list[list[str]] = Field(default_factory=list)
