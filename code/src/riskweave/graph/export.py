"""Graph export utilities supporting JSON, GraphML, and Cypher (PLAN.md §11.10, §21)."""

from __future__ import annotations

import io
import json
from datetime import datetime

import networkx as nx

from riskweave.graph.store import GraphStore


def _cypher_escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace("'", "\\'")


def export_graph(store: GraphStore, *, fmt: str = "json", as_of: datetime | None = None) -> tuple[str, str]:
    """Export the graph in json, graphml, or cypher format; returns (content, media_type)."""
    g = store.as_of(as_of) if as_of is not None else store.g
    fmt_low = fmt.strip().lower()

    if fmt_low == "json":
        nodes = [
            {
                "id": nid,
                "type": data.get("node_type"),
                "label": data.get("label"),
                "props": data.get("props", {}),
            }
            for nid, data in sorted(g.nodes(data=True))
        ]
        edges = [
            {
                "id": data.get("edge_id", eid),
                "source": src,
                "target": dst,
                "rel": data.get("rel"),
                "confidence": data.get("confidence"),
                "method": data.get("method"),
                "disputed": data.get("disputed", False),
            }
            for src, dst, eid, data in sorted(g.edges(keys=True, data=True))
        ]
        return json.dumps({"nodes": nodes, "edges": edges}, indent=2, sort_keys=True, default=str), "application/json"

    if fmt_low == "graphml":
        simple = nx.MultiDiGraph()
        for nid, data in g.nodes(data=True):
            simple.add_node(
                nid,
                node_type=str(data.get("node_type", "")),
                label=str(data.get("label", "")),
            )
        for src, dst, eid, data in g.edges(keys=True, data=True):
            simple.add_edge(
                src,
                dst,
                key=eid,
                rel=str(data.get("rel", "")),
                confidence=float(data.get("confidence", 0.0)),
                method=str(data.get("method", "")),
            )
        buf = io.BytesIO()
        nx.write_graphml(simple, buf)
        return buf.getvalue().decode("utf-8"), "application/xml"

    if fmt_low == "cypher":
        lines: list[str] = []
        for nid, data in sorted(g.nodes(data=True)):
            ntype = str(data.get("node_type", "Node"))
            label = _cypher_escape(str(data.get("label", nid)))
            lines.append(f"MERGE (n:`{ntype}` {{id: '{_cypher_escape(nid)}', label: '{label}'}});")
        for src, dst, _, data in sorted(g.edges(keys=True, data=True)):
            rel = str(data.get("rel", "RELATED_TO"))
            conf = float(data.get("confidence", 0.0))
            meth = _cypher_escape(str(data.get("method", "")))
            lines.append(
                f"MATCH (a {{id: '{_cypher_escape(src)}'}}), (b {{id: '{_cypher_escape(dst)}'}}) "
                f"MERGE (a)-[:`{rel}` {{confidence: {conf}, method: '{meth}'}}]->(b);"
            )
        return "\n".join(lines) + ("\n" if lines else ""), "text/plain"

    raise ValueError(f"Unsupported graph export format: {fmt}")
