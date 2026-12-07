"""Graph path precomputation, Dijkstra/BFS path relevance, and Cytoscape subgraph builder (PLAN.md §11.6, §11.10)."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Any

import networkx as nx

from riskweave.models.insight import Insight

STRUCTURAL_FORWARD_RELS = {"AFFECTS", "TESTS", "OBSERVES", "MITIGATES", "MONITORS", "SUPPORTS"}
STRUCTURAL_REVERSE_RELS = {"OPERATES_ON", "MONITORS"}
BIDIRECTIONAL_RELS = {"DEPENDS_ON"}


@dataclass(frozen=True)
class EntityFMPath:
    entity_id: str
    fm_id: str
    score: float
    path: list[str]


def _structural_neighbors(
    g: nx.MultiDiGraph,
    node_id: str,
    *,
    depends_on_factor: float = 0.80,
) -> list[tuple[str, float, str]]:
    """Yield (neighbor_id, step_weight, rel) along allowed structural relations."""
    if node_id not in g:
        return []
    neighbors: dict[tuple[str, str], float] = {}

    for _, dst, data in g.out_edges(node_id, data=True):
        rel = str(data.get("rel", ""))
        conf = float(data.get("confidence", 1.0))
        if rel in STRUCTURAL_FORWARD_RELS:
            w = conf
        elif rel in BIDIRECTIONAL_RELS:
            w = conf * depends_on_factor
        else:
            continue
        key = (dst, rel)
        neighbors[key] = max(neighbors.get(key, 0.0), w)

    for src, _, data in g.in_edges(node_id, data=True):
        rel = str(data.get("rel", ""))
        conf = float(data.get("confidence", 1.0))
        if rel in STRUCTURAL_REVERSE_RELS:
            w = conf
        elif rel in BIDIRECTIONAL_RELS:
            w = conf * depends_on_factor
        else:
            continue
        key = (src, rel)
        neighbors[key] = max(neighbors.get(key, 0.0), w)

    return sorted(((dst, w, rel) for (dst, rel), w in neighbors.items()), key=lambda x: (x[0], x[2]))


def precompute_entity_to_fm_paths(
    g: nx.MultiDiGraph,
    *,
    max_hops: int = 4,
    hop_decay: float = 0.75,
    depends_on_factor: float = 0.80,
) -> dict[tuple[str, str], EntityFMPath]:
    """Compute highest-scoring simple path from every reference entity to every FailureMode."""
    fm_ids = sorted(
        nid for nid, data in g.nodes(data=True) if data.get("node_type") == "FailureMode"
    )
    entity_types = {"Application", "Process", "Control", "KRIDefinition", "Vendor", "OrgUnit"}
    entity_ids = sorted(
        nid for nid, data in g.nodes(data=True) if data.get("node_type") in entity_types
    )
    best_map: dict[tuple[str, str], EntityFMPath] = {}
    fm_set = set(fm_ids)

    for src in entity_ids:
        # Dijkstra on -log(score), tracking hop count <= max_hops
        # Heap items: (neg_log_score, hop_count, current_node, path_list, raw_product)
        heap: list[tuple[float, int, str, list[str], float]] = [(0.0, 0, src, [src], 1.0)]
        visited_best: dict[tuple[str, int], float] = {}

        while heap:
            cost, hops, cur, path, prod = heapq.heappop(heap)
            if hops > 0 and cur in fm_set:
                score = prod * (hop_decay ** (hops - 1))
                key = (src, cur)
                if key not in best_map or score > best_map[key].score:
                    best_map[key] = EntityFMPath(entity_id=src, fm_id=cur, score=round(score, 6), path=list(path))
                continue
            if hops >= max_hops:
                continue
            for nxt, w, _ in _structural_neighbors(g, cur, depends_on_factor=depends_on_factor):
                if nxt in path or w <= 0.0:
                    continue
                new_prod = prod * w
                new_hops = hops + 1
                new_cost = -math.log(max(new_prod * (hop_decay ** max(0, new_hops - 1)), 1e-12))
                state_key = (nxt, new_hops)
                if state_key not in visited_best or new_cost < visited_best[state_key]:
                    visited_best[state_key] = new_cost
                    heapq.heappush(heap, (new_cost, new_hops, nxt, path + [nxt], new_prod))

    return best_map


def best_paths(
    g: nx.MultiDiGraph,
    sources: list[str],
    target: str,
    *,
    k: int = 3,
    max_hops: int = 5,
    hop_decay: float = 0.75,
    depends_on_factor: float = 0.80,
) -> list[dict[str, Any]]:
    """Find top-k simple paths from source nodes to target node."""
    found: list[dict[str, Any]] = []
    for src in sorted(sources):
        if src not in g or target not in g:
            continue
        heap: list[tuple[float, int, str, list[str], list[dict[str, Any]], float]] = [
            (0.0, 0, src, [src], [], 1.0)
        ]
        seen_paths: set[tuple[str, ...]] = set()
        visited_best: dict[tuple[str, int], float] = {}
        while heap and len(found) < k * max(1, len(sources)):
            cost, hops, cur, path, edges_meta, prod = heapq.heappop(heap)
            if hops > 0 and cur == target:
                tup = tuple(path)
                if tup not in seen_paths:
                    seen_paths.add(tup)
                    score = round(prod * (hop_decay ** max(0, hops - 1)), 4)
                    found.append({"from": src, "to": target, "nodes": path, "edges": edges_meta, "score": score})
                continue
            if hops >= max_hops:
                continue
            # Direct INDICATES / EXPLAINED_BY / CONTRADICTS edges also allowed on hop 1 from signal
            candidates = _structural_neighbors(g, cur, depends_on_factor=depends_on_factor)
            if hops == 0:
                for _, dst, data in g.out_edges(cur, data=True):
                    if data.get("rel") in {"INDICATES", "INTRODUCED_BY", "EXPLAINED_BY", "CONTRADICTS"}:
                        candidates.append((dst, float(data.get("confidence", 0.5)), str(data.get("rel"))))
            for nxt, w, rel in candidates:
                if nxt in path or w <= 0.0:
                    continue
                new_prod = prod * w
                new_hops = hops + 1
                new_cost = -math.log(max(new_prod * (hop_decay ** max(0, new_hops - 1)), 1e-12))
                sk = (nxt, new_hops)
                if sk in visited_best and new_cost >= visited_best[sk]:
                    continue
                visited_best[sk] = new_cost
                heapq.heappush(
                    heap,
                    (
                        new_cost,
                        new_hops,
                        nxt,
                        path + [nxt],
                        edges_meta + [{"source": cur, "target": nxt, "rel": rel, "confidence": round(w, 4)}],
                        new_prod,
                    ),
                )
    found.sort(key=lambda item: (-float(item["score"]), tuple(item["nodes"])))
    return found[:k]


def evidence_subgraph(g: nx.MultiDiGraph, insight: Insight, *, max_nodes: int = 150) -> dict[str, Any]:
    """Build Cytoscape JSON subgraph uniting best paths for all supporting evidence (PLAN.md §11.10, §15.3)."""
    selected_nodes: dict[str, dict[str, Any]] = {}
    selected_edges: dict[str, dict[str, Any]] = {}
    highlighted_paths: list[list[str]] = []

    def _add_node(nid: str, weight: float = 0.0) -> None:
        if nid in selected_nodes or len(selected_nodes) >= max_nodes:
            return
        ndata = g.nodes.get(nid, {})
        selected_nodes[nid] = {
            "data": {
                "id": nid,
                "label": str(ndata.get("label", nid)),
                "type": str(ndata.get("node_type", "Entity")),
                "weight": round(weight, 4),
            }
        }

    def _add_edge(src: str, dst: str, eid: str, rel: str, conf: float, method: str) -> None:
        if src not in selected_nodes or dst not in selected_nodes:
            return
        if eid in selected_edges:
            return
        selected_edges[eid] = {
            "data": {
                "id": eid,
                "source": src,
                "target": dst,
                "rel": rel,
                "confidence": round(float(conf), 4),
                "method": method,
            }
        }

    if insight.failure_mode is not None:
        fm_id = insight.failure_mode.id
        _add_node(fm_id, weight=insight.confidence.p_mid)
        if insight.failure_mode.risk_theme is not None:
            rt_id = insight.failure_mode.risk_theme.id
            _add_node(rt_id, weight=0.5)
            for _, dst, eid, data in g.out_edges(fm_id, keys=True, data=True):
                if dst == rt_id:
                    _add_edge(fm_id, dst, eid, str(data.get("rel", "BELONGS_TO")), data.get("confidence", 1.0), str(data.get("method", "reference")))

    for ent in sorted(insight.affected_entities, key=lambda e: (-e.weight, e.id)):
        _add_node(ent.id, weight=ent.weight)

    # Top supporting evidence items and their path nodes
    for ev in sorted(insight.evidence, key=lambda item: (-item.weight, item.signal_id)):
        if len(selected_nodes) >= max_nodes:
            break
        _add_node(ev.signal_id, weight=ev.weight)
        path = ev.link.path
        if path:
            highlighted_paths.append(list(path))
            for idx, pnode in enumerate(path):
                _add_node(pnode, weight=ev.weight if idx == 0 else 0.3)
            for a, b in zip(path, path[1:]):
                # Look up matching edge in either direction (OPERATES_ON reversed in path)
                matched = False
                if g.has_edge(a, b):
                    for eid, data in g[a][b].items():
                        _add_edge(a, b, eid, str(data.get("rel", "")), data.get("confidence", 0.5), str(data.get("method", "graph")))
                        matched = True
                        break
                if not matched and g.has_edge(b, a):
                    for eid, data in g[b][a].items():
                        _add_edge(b, a, eid, str(data.get("rel", "")), data.get("confidence", 0.5), str(data.get("method", "graph")))
                        matched = True
                        break
                if not matched:
                    _add_edge(a, b, f"path-{a}-{b}", "RELATED_TO", ev.link.confidence, "path")

    # Add structural edges among selected nodes
    node_set = set(selected_nodes.keys())
    for src in sorted(node_set):
        if src not in g:
            continue
        for _, dst, eid, data in g.out_edges(src, keys=True, data=True):
            if dst in node_set:
                _add_edge(src, dst, eid, str(data.get("rel", "")), data.get("confidence", 0.5), str(data.get("method", "")))

    return {
        "nodes": list(selected_nodes.values()),
        "edges": list(selected_edges.values()),
        "highlighted_paths": highlighted_paths,
    }
