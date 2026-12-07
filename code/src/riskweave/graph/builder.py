"""GraphService orchestrating incremental KG updates and linkers (PLAN.md §11.2, AGENTS.md §5)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from riskweave.db.repositories import ReferenceRepo, SignalRepo
from riskweave.graph.linkers import (
    ContradictionLinker,
    EntityInferenceLinker,
    ExplainedByLinker,
    ExplicitLinker,
    GraphPathLinker,
    LinkerContext,
    RemediationLinker,
    SemanticLinker,
    TemporalLinker,
)
from riskweave.graph.paths import EntityFMPath, precompute_entity_to_fm_paths
from riskweave.graph.store import GraphStore
from riskweave.models.common import EntityType, SourceType, ensure_utc
from riskweave.models.graph import EdgeProposal, GraphDelta
from riskweave.models.records import Entity, Signal
from riskweave.semantic.tfidf_matcher import SemanticMatcher

_NODE_TYPE_FOR_SOURCE: dict[SourceType, str] = {
    SourceType.ISSUE: "Issue",
    SourceType.ORE: "ORE",
    SourceType.INCIDENT: "Incident",
    SourceType.CONTROL_TEST: "ControlTest",
    SourceType.DEFECT: "Defect",
    SourceType.KRI: "KRIObservation",
    SourceType.SECURITY_ALERT: "SecurityAlert",
    SourceType.COMPLAINT: "Complaint",
    SourceType.CHANGE: "Change",
    SourceType.BUSINESS_EVENT: "BusinessEvent",
    SourceType.ANOMALY_EPISODE: "AnomalyEpisode",
    SourceType.BURST_EPISODE: "BurstEpisode",
}


class GraphRepos:
    """Repository bundle for GraphService."""

    def __init__(self, *, reference: ReferenceRepo, signal: SignalRepo) -> None:
        self.reference = reference
        self.signal = signal


class GraphService:
    """Maintains the reference ontology and incrementally links signals each tick."""

    def __init__(
        self,
        store: GraphStore,
        matcher: SemanticMatcher,
        repos: GraphRepos,
        audit: Any,
        rules: dict[str, Any],
    ) -> None:
        self.store = store
        self.matcher = matcher
        self.repos = repos
        self.audit = audit
        self.rules = rules
        self._best_entity_paths: dict[tuple[str, str], EntityFMPath] = {}
        self._reference_loaded = False
        self._linkers = [
            ExplicitLinker(),
            EntityInferenceLinker(),
            SemanticLinker(),
            GraphPathLinker(),
            TemporalLinker(),
            ExplainedByLinker(),
            ContradictionLinker(),
            RemediationLinker(),
        ]

    def reset_state(self) -> None:
        self._reference_loaded = False
        self._best_entity_paths = {}
        self.store.clear_memory()

    def ensure_reference_layer(self, sim_now: datetime) -> None:
        """Populate reference entities and structural ontology edges if not yet loaded."""
        if self._reference_loaded and any(
            d.get("node_type") == "FailureMode" for _, d in self.store.g.nodes(data=True)
        ):
            if not self._best_entity_paths:
                self._recompute_best_paths()
            return

        entities: list[Entity] = self.repos.reference.list_all()
        for ent in entities:
            props = dict(ent.attributes)
            self.store.upsert_node(
                ent.entity_id,
                str(ent.entity_type),
                ent.name,
                props,
                sim_now=sim_now,
                audit_change=False,
            )

        for ent in entities:
            if ent.entity_type == EntityType.FAILURE_MODE:
                theme_id = ent.attributes.get("theme_id")
                if theme_id:
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(theme_id),
                        "BELONGS_TO",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
            elif ent.entity_type == EntityType.CONTROL:
                owner = ent.attributes.get("owner_ou")
                if owner:
                    self.store.upsert_edge(
                        str(owner),
                        ent.entity_id,
                        "OWNS",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
                for target in ent.attributes.get("mitigates", []):
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(target),
                        "MITIGATES",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
                for target in ent.attributes.get("operates_on", []):
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(target),
                        "OPERATES_ON",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
            elif ent.entity_type == EntityType.KRI_DEFINITION:
                for target in ent.attributes.get("monitors", []):
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(target),
                        "MONITORS",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
            elif ent.entity_type == EntityType.APPLICATION:
                owner = ent.attributes.get("owner_ou")
                if owner:
                    self.store.upsert_edge(
                        str(owner),
                        ent.entity_id,
                        "OWNS",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
                for dep in ent.attributes.get("depends_on", []):
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(dep["to_id"]),
                        str(dep.get("type", "DEPENDS_ON")),
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )
                for proc in ent.attributes.get("supports", []):
                    self.store.upsert_edge(
                        ent.entity_id,
                        str(proc),
                        "SUPPORTS",
                        1.0,
                        "reference",
                        sim_now=sim_now,
                        audit_change=False,
                    )

        self._recompute_best_paths()
        self._reference_loaded = True

    def _recompute_best_paths(self) -> None:
        links_cfg = self.rules.get("links", {})
        self._best_entity_paths = precompute_entity_to_fm_paths(
            self.store.g,
            max_hops=int(links_cfg.get("max_hops", 4)),
            hop_decay=float(links_cfg.get("hop_decay", 0.75)),
            depends_on_factor=float(links_cfg.get("depends_on_factor", 0.80)),
        )

    def _is_graph_worthy(self, sig: Signal) -> bool:
        """Apply PLAN.md §8.2 node filtering so the graph stays compact and meaningful."""
        if sig.source_type == SourceType.SECURITY_ALERT:
            if sig.retracted:
                return False
            return sig.severity >= 0.70
        if sig.source_type == SourceType.COMPLAINT:
            if sig.retracted:
                top = self.matcher.top_fms(f"{sig.title} {sig.description}", k=1)
                return bool(top and top[0][1] >= 0.25)
            if (sig.status or "").lower() == "open" or sig.severity >= 0.60:
                return True
            top = self.matcher.top_fms(f"{sig.title} {sig.description}", k=1)
            return bool(top and top[0][1] >= 0.25)
        return True

    def apply(
        self,
        signal_ids: list[str],
        sim_now: datetime,
        recompute_from: datetime | None = None,
    ) -> GraphDelta:
        """Incrementally update KG nodes and run linkers for new/changed signals (PLAN.md §11.2)."""
        utc_now = ensure_utc(sim_now)
        self.ensure_reference_layer(utc_now)

        delta = GraphDelta()
        lookback_days = int(self.rules.get("windows", {}).get("lookback_days", 21))
        win_start = utc_now - timedelta(days=max(lookback_days, 28))
        recent_sigs = self.repos.signal.list_window(
            start=win_start,
            end=utc_now,
            available_until=utc_now,
        )
        all_signals = {s.signal_id: s for s in recent_sigs}

        # Ensure any explicitly passed signal_ids are included
        missing_ids = [sid for sid in signal_ids if sid not in all_signals]
        if missing_ids:
            all_signals.update(self.repos.signal.get_many(missing_ids))

        record_id_to_signal_id = {s.source_record_id: s.signal_id for s in all_signals.values()}
        signals_by_type: dict[str, list[Signal]] = {}
        for s in sorted(all_signals.values(), key=lambda x: (x.event_time, x.signal_id)):
            signals_by_type.setdefault(str(s.source_type), []).append(s)

        # Target signals to process on this tick (split new/changed vs late-recompute subset)
        primary_ids = list(dict.fromkeys(signal_ids))
        recompute_only_ids: list[str] = []

        # If a late record arrived, re-run temporal/contradiction linkers on signals within +/-7d
        if recompute_from is not None and signal_ids:
            late_times = [all_signals[sid].event_time for sid in signal_ids if sid in all_signals]
            if late_times:
                min_lt = min(late_times) - timedelta(days=7)
                max_lt = max(late_times) + timedelta(days=7)
                for s in all_signals.values():
                    if min_lt <= s.event_time <= max_lt and s.signal_id not in primary_ids and s.signal_id in self.store.g:
                        recompute_only_ids.append(s.signal_id)

        # Check recently ended BusinessEvents so ExplainedByLinker can upgrade conf to 0.95 after 48h
        return_h = float(self.rules.get("explained_by", {}).get("confirm_return_hours", 48))
        for be in signals_by_type.get(str(SourceType.BUSINESS_EVENT), []):
            be_end = be.event_end or be.event_time
            if be_end <= utc_now <= be_end + timedelta(hours=return_h + 48):
                if be.signal_id not in primary_ids:
                    primary_ids.append(be.signal_id)

        # 1. Upsert graph nodes for graph-worthy target signals & unresolved entity stubs
        known_ref_ids = self.repos.reference.all_ids()
        worthy_signals: list[Signal] = []
        for sid in sorted(set(primary_ids)):
            sig = all_signals.get(sid)
            if sig is None or not self._is_graph_worthy(sig):
                continue
            worthy_signals.append(sig)
            node_type = _NODE_TYPE_FOR_SOURCE.get(sig.source_type, "Signal")
            props = {
                "source_type": str(sig.source_type),
                "source_record_id": sig.source_record_id,
                "version": sig.version,
                "severity": sig.severity,
                "status": sig.status,
                "event_time": sig.event_time.isoformat(),
                "available_at": sig.available_at.isoformat(),
                "retracted": sig.retracted,
                "flags": sig.flags,
            }
            action = self.store.upsert_node(
                sig.signal_id,
                node_type,
                sig.title[:160],
                props,
                sim_now=utc_now,
                audit_change=False,
            )
            if action == "CREATED":
                delta.nodes_created.append(sig.signal_id)
            elif action == "UPDATED":
                delta.nodes_updated.append(sig.signal_id)

            # EC-09: create Unresolved stub nodes for unknown entities
            for rtype, ids in sig.entity_refs.items():
                if rtype in {"change", "metric"}:
                    continue
                for eid in ids:
                    if eid not in self.store.g and eid not in known_ref_ids:
                        act = self.store.upsert_node(
                            eid,
                            "Unresolved",
                            f"Unresolved: {eid}",
                            {"unresolved": True, "ref_type": rtype},
                            sim_now=utc_now,
                            audit_change=False,
                        )
                        if act == "CREATED":
                            delta.nodes_created.append(eid)

        # 2. Run linkers in deterministic §11.2 order with precomputed entity-signal index
        signal_entities_map: dict[str, set[str]] = {}
        entity_to_graph_signals: dict[str, list[str]] = {}
        for sid, s in all_signals.items():
            ents: set[str] = set()
            if sid in self.store.g:
                for _, dst, data in self.store.g.out_edges(sid, data=True):
                    if data.get("rel") in {"AFFECTS", "TESTS", "OBSERVES"}:
                        ents.add(dst)
            for vals in s.entity_refs.values():
                ents.update(vals)
            signal_entities_map[sid] = ents
            if sid in self.store.g:
                for ent in ents:
                    entity_to_graph_signals.setdefault(ent, []).append(sid)

        ctx = LinkerContext(
            store=self.store,
            matcher=self.matcher,
            rules=self.rules,
            sim_now=utc_now,
            best_entity_paths=self._best_entity_paths,
            all_signals=all_signals,
            record_id_to_signal_id=record_id_to_signal_id,
            signals_by_type=signals_by_type,
            signal_entities_map=signal_entities_map,
            entity_to_graph_signals=entity_to_graph_signals,
        )

        min_edge_conf = float(self.rules.get("links", {}).get("min_edge_confidence", 0.15))

        recompute_signals = [all_signals[sid] for sid in sorted(set(recompute_only_ids)) if sid in all_signals]
        for linker in self._linkers:
            targets = (
                worthy_signals + recompute_signals
                if recompute_signals and linker.name in {"temporal", "contradiction"}
                else worthy_signals
            )
            for sig in targets:
                proposals: list[EdgeProposal] = linker.link(sig, ctx)
                for prop in proposals:
                    if prop.confidence < min_edge_conf and not (sig.retracted and prop.method == "combined"):
                        continue
                    eid, e_act = self.store.upsert_edge(
                        prop.src,
                        prop.dst,
                        prop.rel,
                        prop.confidence,
                        prop.method,
                        prop.evidence,
                        sim_now=utc_now,
                        disputed=prop.disputed,
                        audit_change=False,
                        allow_lower_conf=(prop.method == "combined" and sig.retracted),
                    )
                    if e_act == "CREATED":
                        delta.edges_created.append(eid)
                    elif e_act == "UPDATED":
                        delta.edges_updated.append(eid)
                    if prop.rel == "INDICATES":
                        delta.affected_fms.add(prop.dst)
                        if prop.method == "combined":
                            ctx.fm_links_by_signal.pop(prop.src, None)
                    elif prop.rel in {"AFFECTS", "TESTS", "OBSERVES"}:
                        delta.affected_entities.add(prop.dst)
                        ctx.signal_entities_map.setdefault(prop.src, set()).add(prop.dst)
                        if prop.src in self.store.g:
                            lst = ctx.entity_to_graph_signals.setdefault(prop.dst, [])
                            if prop.src not in lst:
                                lst.append(prop.src)

        if delta.nodes_created or delta.nodes_updated or delta.edges_created or delta.edges_updated:
            self.audit.append(
                "GRAPH_BATCH",
                object_type="kg",
                object_id=utc_now.isoformat(),
                payload={
                    "nodes_created": len(delta.nodes_created),
                    "nodes_updated": len(delta.nodes_updated),
                    "edges_created": len(delta.edges_created),
                    "edges_updated": len(delta.edges_updated),
                },
                sim_time=utc_now,
            )

        return delta
