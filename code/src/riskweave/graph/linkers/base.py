"""Base classes and shared context for Knowledge Graph linkers (PLAN.md §11.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from riskweave.graph.paths import EntityFMPath
from riskweave.graph.store import GraphStore
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal
from riskweave.semantic.tfidf_matcher import SemanticMatcher


@dataclass
class LinkerContext:
    """Shared per-tick context passed to every Knowledge Graph linker."""

    store: GraphStore
    matcher: SemanticMatcher
    rules: dict[str, Any]
    sim_now: datetime
    best_entity_paths: dict[tuple[str, str], EntityFMPath]
    all_signals: dict[str, Signal]
    record_id_to_signal_id: dict[str, str]
    signals_by_type: dict[str, list[Signal]] = field(default_factory=dict)
    signal_entities_map: dict[str, set[str]] = field(default_factory=dict)
    entity_to_graph_signals: dict[str, list[str]] = field(default_factory=dict)
    fm_links_by_signal: dict[str, dict[str, float]] = field(default_factory=dict)
    entity_1hop_cache: dict[str, set[str]] = field(default_factory=dict)
    period_end_cache: dict[str, str | None] = field(default_factory=dict)


class Linker(Protocol):
    name: str
    version: int

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]: ...
