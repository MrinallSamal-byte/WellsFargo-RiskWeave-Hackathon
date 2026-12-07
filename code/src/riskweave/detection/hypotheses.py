"""Hypothesis scope clustering and stable ID tracking (PLAN.md §8.4, §13.1, §13.9)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import networkx as nx

from riskweave.db.repositories import HypothesisRecord, SignalRepo
from riskweave.graph.reasoning import signal_entities, supporting_signals
from riskweave.graph.store import GraphStore
from riskweave.models.graph import LinkInfo
from riskweave.models.records import Signal


@dataclass
class HypothesisCandidate:
    hypothesis_id: str
    failure_mode_id: str
    scope_key: str
    scope_entities: list[str]
    items: list[tuple[Signal, LinkInfo]]
    evolved_from: str | None = None


def _entity_component_graph(store: GraphStore, touched_entities: set[str]) -> nx.Graph:
    """Build undirected connectivity over touched entities through structural KG edges."""
    ug = nx.Graph()
    for ent in sorted(touched_entities):
        ug.add_node(ent)

    allowed_rels = {"DEPENDS_ON", "SUPPORTS", "OPERATES_ON", "MONITORS", "OWNS"}
    g = store.g
    for ent in sorted(touched_entities):
        if ent not in g:
            continue
        for _, dst, data in g.out_edges(ent, data=True):
            if data.get("rel") in allowed_rels and dst in touched_entities:
                ug.add_edge(ent, dst)
            elif data.get("rel") in allowed_rels:
                # Bridge via shared 1-hop neighbor (e.g. two apps supporting same process, or control operating on app)
                for _, dst2, d2 in g.out_edges(dst, data=True):
                    if d2.get("rel") in allowed_rels and dst2 in touched_entities:
                        ug.add_edge(ent, dst2)
                for src2, _, d2 in g.in_edges(dst, data=True):
                    if d2.get("rel") in allowed_rels and src2 in touched_entities:
                        ug.add_edge(ent, src2)
        for src_e, _, data in g.in_edges(ent, data=True):
            if data.get("rel") in allowed_rels and src_e in touched_entities:
                ug.add_edge(ent, src_e)
            elif data.get("rel") in allowed_rels:
                for _, dst2, d2 in g.out_edges(src_e, data=True):
                    if d2.get("rel") in allowed_rels and dst2 in touched_entities:
                        ug.add_edge(ent, dst2)
                for src2, _, d2 in g.in_edges(src_e, data=True):
                    if d2.get("rel") in allowed_rels and src2 in touched_entities:
                        ug.add_edge(ent, src2)
    return ug


def build_hypothesis_candidates(
    *,
    store: GraphStore,
    signal_repo: SignalRepo,
    sim_now: datetime,
    rules: dict[str, Any],
    existing_hypotheses: list[HypothesisRecord],
) -> list[HypothesisCandidate]:
    """Group each FailureMode's supporting evidence into connected entity scopes (PLAN.md §13.1)."""
    lookback = int(rules.get("windows", {}).get("lookback_days", 21))
    min_link = float(rules.get("links", {}).get("min_support_link", 0.30))
    evolve_j = float(rules.get("thresholds", {}).get("scope_evolve_jaccard", 0.30))
    merge_j = float(rules.get("thresholds", {}).get("scope_merge_jaccard", 0.50))

    start = sim_now - timedelta(days=lookback)
    fm_ids = sorted(
        nid for nid, data in store.g.nodes(data=True) if data.get("node_type") == "FailureMode"
    )

    existing_by_fm: dict[str, list[HypothesisRecord]] = {}
    for h in existing_hypotheses:
        existing_by_fm.setdefault(h.failure_mode_id, []).append(h)

    candidates: list[HypothesisCandidate] = []
    for fm_id in fm_ids:
        items = supporting_signals(store, signal_repo, fm_id, start, sim_now, min_link=min_link)
        if not items:
            continue

        item_ents: list[tuple[Signal, LinkInfo, set[str]]] = []
        all_ents: set[str] = set()
        entity_weight: dict[str, float] = {}
        for sig, info in items:
            ents = {e for e in signal_entities(store, sig) if not e.startswith("SIG-")}
            item_ents.append((sig, info, ents))
            all_ents.update(ents)
            for e in ents:
                entity_weight[e] = entity_weight.get(e, 0.0) + sig.severity * info.confidence

        if not all_ents:
            # Unscoped semantic-only cluster
            scope_key = "UNSCOPED"
            clusters = [(set(), items)]
        else:
            ug = _entity_component_graph(store, all_ents)
            comps = sorted(
                (set(c) for c in nx.connected_components(ug)),
                key=lambda c: (-sum(entity_weight.get(e, 0.0) for e in c), sorted(c)[0]),
            )
            clusters = []
            unassigned = list(item_ents)
            for comp in comps:
                comp_items = [(s, li) for s, li, es in unassigned if es & comp]
                if comp_items:
                    clusters.append((comp, comp_items))
            leftovers = [(s, li) for s, li, es in unassigned if not es]
            if leftovers:
                if clusters:
                    clusters[0][1].extend(leftovers)
                else:
                    clusters.append((set(), leftovers))

        # Merge components that overlap heavily in signals (>= merge_j)
        merged_clusters: list[tuple[set[str], list[tuple[Signal, LinkInfo]]]] = []
        for comp, c_items in clusters:
            c_sig_ids = {s.signal_id for s, _ in c_items}
            merged = False
            for idx, (m_comp, m_items) in enumerate(merged_clusters):
                m_sig_ids = {s.signal_id for s, _ in m_items}
                union = c_sig_ids | m_sig_ids
                if union and (len(c_sig_ids & m_sig_ids) / len(union)) >= merge_j:
                    new_comp = m_comp | comp
                    seen_ids = m_sig_ids
                    combined_items = list(m_items)
                    for item in c_items:
                        if item[0].signal_id not in seen_ids:
                            combined_items.append(item)
                            seen_ids.add(item[0].signal_id)
                    merged_clusters[idx] = (new_comp, combined_items)
                    merged = True
                    break
            if not merged:
                merged_clusters.append((comp, c_items))

        prior_hyps = sorted(existing_by_fm.get(fm_id, []), key=lambda h: (h.created_tick, h.hypothesis_id))
        used_hyp_ids: set[str] = set()

        for comp, c_items in merged_clusters:
            top3 = sorted(comp, key=lambda e: (-entity_weight.get(e, 0.0), e))[:3]
            scope_key = "|".join(sorted(top3)) if top3 else "UNSCOPED"
            scope_entities = sorted(comp)

            matched_id: str | None = None
            evolved_from: str | None = None
            best_j = 0.0
            for ph in prior_hyps:
                if ph.hypothesis_id in used_hyp_ids:
                    continue
                ph_set = set(ph.scope_entities)
                if not ph_set and not comp:
                    j = 1.0
                elif ph_set or comp:
                    j = len(ph_set & comp) / len(ph_set | comp)
                else:
                    j = 0.0
                if j >= evolve_j and j > best_j:
                    best_j = j
                    matched_id = ph.hypothesis_id

            if matched_id is None:
                # Check if partially overlapping with an older hypothesis -> mark EVOLVED_FROM
                for ph in prior_hyps:
                    if set(ph.scope_entities) & comp:
                        evolved_from = ph.hypothesis_id
                        break
                h_hash = hashlib.sha1(f"{fm_id}|{scope_key}".encode("utf-8")).hexdigest()[:8]
                matched_id = f"HYP-{fm_id}-{h_hash}"

            used_hyp_ids.add(matched_id)
            c_items_sorted = sorted(c_items, key=lambda pair: (pair[0].event_time, pair[0].signal_id))
            candidates.append(
                HypothesisCandidate(
                    hypothesis_id=matched_id,
                    failure_mode_id=fm_id,
                    scope_key=scope_key,
                    scope_entities=scope_entities,
                    items=c_items_sorted,
                    evolved_from=evolved_from,
                )
            )

    candidates.sort(key=lambda c: c.hypothesis_id)
    return candidates
