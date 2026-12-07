"""Knowledge Graph proposal, delta, and reasoning contracts (PLAN.md §11, AGENTS.md §5)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from riskweave.models.common import RiskWeaveModel


class EdgeProposal(RiskWeaveModel):
    """Candidate directed edge emitted by a graph linker."""

    src: str
    dst: str
    rel: str
    confidence: float = Field(ge=0.0, le=1.0)
    method: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    disputed: bool = False


class GraphDelta(RiskWeaveModel):
    """Summary of Knowledge Graph mutations applied during a tick."""

    nodes_created: list[str] = Field(default_factory=list)
    nodes_updated: list[str] = Field(default_factory=list)
    edges_created: list[str] = Field(default_factory=list)
    edges_updated: list[str] = Field(default_factory=list)
    edges_closed: list[str] = Field(default_factory=list)
    affected_fms: set[str] = Field(default_factory=set)
    affected_entities: set[str] = Field(default_factory=set)


class LinkInfo(RiskWeaveModel):
    """Breakdown of how a signal links to a failure mode (PLAN.md §11.6, AGENTS.md §5)."""

    confidence: float = Field(ge=0.0, le=1.0)
    explicit: float = 0.0
    semantic: float = 0.0
    graph: float = 0.0
    path: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)
    disputed: bool = False


class CounterInfo(RiskWeaveModel):
    """Counter-evidence item weakening or contradicting a hypothesis (PLAN.md §13.3)."""

    signal_id: str | None = None
    counter_type: str
    reason: str
    weight: float = Field(ge=0.0)
    covers_period: bool = True
    target_id: str | None = None
