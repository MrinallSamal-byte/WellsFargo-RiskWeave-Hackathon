"""As-of Cytoscape serializer and neighbourhood query helpers (PLAN.md §11.10, §19)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import networkx as nx

from riskweave.graph.store import GraphStore


def graph_view(
    store: GraphStore,
    *,
    as_of: datetime | None = None,
    types: set[str] | None = None,
    focus: str | None = None,
    depth: int = 2,
    limit: int = 150,
) -> dict[str, Any]:
    """Return Cytoscape JSON subgraph filtered by as_of, node types, and optional BFS focus."""
    g: nx.MultiDiGraph = store.as_of(as_of) if as_of is not None else store.g

    if focus and focus in g:
        undir = g.to_undirected()
        lengths = nx.single_source_shortest_path_length(undir, focus, cutoff=max(1, depth))
        candidate_nodes = sorted(lengths.keys(), key=lambda nid: (lengths[nid], nid))
    else:
        candidate_nodes = sorted(g.nodes())

    if types:
        candidate_nodes = [nid for nid in candidate_nodes if str(g.nodes[nid].get("node_type")) in types]

    selected = candidate_nodes[:limit]
    selected_set = set(selected)

    nodes = [
        {
            "data": {
                "id": nid,
                "label": str(g.nodes[nid].get("label", nid)),
                "type": str(g.nodes[nid].get("node_type", "Entity")),
                "props": g.nodes[nid].get("props", {}),
            }
        }
        for nid in selected
    ]
    edges: list[dict[str, Any]] = []
    for src in selected:
        for _, dst, eid, data in g.out_edges(src, keys=True, data=True):
            if dst in selected_set:
                edges.append(
                    {
                        "data": {
                            "id": eid,
                            "source": src,
                            "target": dst,
                            "rel": str(data.get("rel", "")),
                            "confidence": float(data.get("confidence", 0.0)),
                            "method": str(data.get("method", "")),
                            "disputed": bool(data.get("disputed", False)),
                        }
                    }
                )
    return {"nodes": nodes, "edges": edges, "total_matching": len(candidate_nodes)}
