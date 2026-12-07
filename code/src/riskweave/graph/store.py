"""Temporal Knowledge Graph store backed by NetworkX + SQLite kg_node/kg_edge (PLAN.md §11.1)."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from datetime import datetime
from typing import Any

import networkx as nx
from sqlalchemy import Engine, and_, select

from riskweave.db.schema import kg_edge, kg_node
from riskweave.db.session import get_connection
from riskweave.models.common import ensure_utc, serialize_utc


def make_edge_id(src: str, rel: str, dst: str, method: str) -> str:
    """Deterministic edge identifier preventing duplicates across linker re-runs."""
    return hashlib.sha1(f"{src}|{rel}|{dst}|{method}".encode("utf-8")).hexdigest()[:12]


class GraphStore:
    """In-memory NetworkX MultiDiGraph synchronized with temporally versioned SQLite tables (PLAN.md §11.1).

    A replay writes the graph from a worker thread while request handlers read it (PLAN.md §19). Every change to
    the in-memory graph happens under a short lock; code outside the replay reads through the locked methods or
    through ``read_view()``, never by looping over ``self.g``.
    """

    def __init__(self, engine: Engine, audit: Any) -> None:
        self.engine = engine
        self.audit = audit
        self._lock = threading.RLock()
        self.g = nx.MultiDiGraph()
        self._node_versions: dict[str, int] = {}
        self._edge_versions: dict[str, int] = {}
        self._edge_keys: dict[str, tuple[str, str, str]] = {}
        self._disputed_signals: set[str] = set()
        self.reload_from_db()

    def read_view(self) -> GraphStore:
        """Frozen private copy of the live graph for request handlers (PLAN.md §19, §21). Read-only."""
        view = copy.copy(self)
        view._lock = threading.RLock()
        with self._lock:
            view.g = nx.freeze(self.g.copy())
            view._disputed_signals = set(self._disputed_signals)
        return view

    def clear_memory(self) -> None:
        """Drop the in-memory graph (SQLite rows are untouched)."""
        with self._lock:
            self.g.clear()
            self._node_versions.clear()
            self._edge_versions.clear()
            self._edge_keys.clear()
            self._disputed_signals.clear()

    def reload_from_db(self) -> None:
        """Rebuild the current in-memory MultiDiGraph from active SQLite rows."""
        with get_connection(self.engine) as conn:
            nodes = conn.execute(
                select(kg_node).where(kg_node.c.valid_to.is_(None)).order_by(kg_node.c.node_id)
            ).mappings().all()
            edges = conn.execute(
                select(kg_edge).where(kg_edge.c.valid_to.is_(None)).order_by(kg_edge.c.edge_id)
            ).mappings().all()

        # readers never see a half-rebuilt graph
        with self._lock:
            self.clear_memory()
            self._load_rows(nodes, edges)

    def _load_rows(self, nodes: Any, edges: Any) -> None:
        """Fill the in-memory graph from node and edge rows; the caller holds the lock."""
        for n in nodes:
            nid = str(n["node_id"])
            props = json.loads(n["props_json"])
            self.g.add_node(
                nid,
                node_type=n["node_type"],
                label=n["label"],
                props=props,
                valid_from=n["valid_from"],
                version=int(n["version"]),
            )
            self._node_versions[nid] = int(n["version"])
            if props.get("disputed"):
                self._disputed_signals.add(nid)

        for e in edges:
            eid = str(e["edge_id"])
            src, dst = str(e["src"]), str(e["dst"])
            if bool(e["disputed"]):
                self._disputed_signals.add(src)
            if src not in self.g:
                self.g.add_node(src, node_type="Unknown", label=src, props={})
            if dst not in self.g:
                self.g.add_node(dst, node_type="Unknown", label=dst, props={})
            self.g.add_edge(
                src,
                dst,
                key=eid,
                edge_id=eid,
                rel=e["rel"],
                confidence=float(e["confidence"]),
                method=e["method"],
                evidence=json.loads(e["evidence_json"]),
                disputed=bool(e["disputed"]),
                valid_from=e["valid_from"],
                version=int(e["version"]),
            )
            self._edge_versions[eid] = int(e["version"])
            self._edge_keys[eid] = (src, dst, eid)

    def upsert_node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        props: dict[str, Any],
        *,
        sim_now: datetime,
        audit_change: bool = True,
    ) -> str | None:
        """Create or version-update a graph node; returns 'CREATED', 'UPDATED', or None if unchanged."""
        utc_str = serialize_utc(ensure_utc(sim_now))
        existing = self.g.nodes.get(node_id)
        if existing is not None:
            if (
                existing.get("node_type") == node_type
                and existing.get("label") == label
                and existing.get("props") == props
            ):
                return None
            prev_ver = self._node_versions.get(node_id, 1)
            new_ver = prev_ver + 1
            with get_connection(self.engine, write=True) as conn:
                conn.execute(
                    kg_node.update()
                    .where(and_(kg_node.c.node_id == node_id, kg_node.c.valid_to.is_(None)))
                    .values(valid_to=utc_str)
                )
                conn.execute(
                    kg_node.insert(),
                    {
                        "node_id": node_id,
                        "version": new_ver,
                        "node_type": node_type,
                        "label": label,
                        "props_json": json.dumps(props, sort_keys=True, default=str, separators=(",", ":")),
                        "valid_from": utc_str,
                        "valid_to": None,
                    },
                )
            with self._lock:
                self.g.add_node(
                    node_id,
                    node_type=node_type,
                    label=label,
                    props=dict(props),
                    valid_from=utc_str,
                    version=new_ver,
                )
            self._node_versions[node_id] = new_ver
            if audit_change:
                self.audit.append(
                    "GRAPH_NODE_UPDATED",
                    object_type="kg_node",
                    object_id=node_id,
                    payload={"node_type": node_type, "version": new_ver},
                    sim_time=sim_now,
                )
            return "UPDATED"

        with get_connection(self.engine, write=True) as conn:
            conn.execute(
                kg_node.insert(),
                {
                    "node_id": node_id,
                    "version": 1,
                    "node_type": node_type,
                    "label": label,
                    "props_json": json.dumps(props, sort_keys=True, default=str, separators=(",", ":")),
                    "valid_from": utc_str,
                    "valid_to": None,
                },
            )
        with self._lock:
            self.g.add_node(
                node_id,
                node_type=node_type,
                label=label,
                props=dict(props),
                valid_from=utc_str,
                version=1,
            )
        self._node_versions[node_id] = 1
        if audit_change:
            self.audit.append(
                "GRAPH_NODE_CREATED",
                object_type="kg_node",
                object_id=node_id,
                payload={"node_type": node_type, "label": label},
                sim_time=sim_now,
            )
        return "CREATED"

    def upsert_edge(
        self,
        src: str,
        dst: str,
        rel: str,
        confidence: float,
        method: str,
        evidence: dict[str, Any] | None = None,
        *,
        sim_now: datetime,
        disputed: bool = False,
        audit_change: bool = True,
        allow_lower_conf: bool = False,
    ) -> tuple[str, str | None]:
        """Create or update an edge (idempotent on src|rel|dst|method); returns (edge_id, action)."""
        eid = make_edge_id(src, rel, dst, method)
        utc_str = serialize_utc(ensure_utc(sim_now))
        ev_dict = dict(evidence or {})
        conf = round(max(0.0, min(1.0, float(confidence))), 4)

        if src in self.g and dst in self.g and self.g.has_edge(src, dst, key=eid):
            cur = self.g[src][dst][eid]
            old_conf = float(cur.get("confidence", 0.0))
            final_conf = conf if allow_lower_conf else max(old_conf, conf)
            final_disputed = bool(disputed or cur.get("disputed", False))
            if (
                abs(final_conf - old_conf) < 1e-4
                and cur.get("evidence") == ev_dict
                and bool(cur.get("disputed", False)) == final_disputed
            ):
                return eid, None

            prev_ver = self._edge_versions.get(eid, 1)
            new_ver = prev_ver + 1
            with get_connection(self.engine, write=True) as conn:
                conn.execute(
                    kg_edge.update()
                    .where(and_(kg_edge.c.edge_id == eid, kg_edge.c.valid_to.is_(None)))
                    .values(valid_to=utc_str)
                )
                conn.execute(
                    kg_edge.insert(),
                    {
                        "edge_id": eid,
                        "version": new_ver,
                        "src": src,
                        "dst": dst,
                        "rel": rel,
                        "confidence": final_conf,
                        "method": method,
                        "evidence_json": json.dumps(ev_dict, sort_keys=True, default=str, separators=(",", ":")),
                        "disputed": final_disputed,
                        "valid_from": utc_str,
                        "valid_to": None,
                    },
                )
            with self._lock:
                self.g[src][dst][eid].update(
                    {
                        "confidence": final_conf,
                        "evidence": ev_dict,
                        "disputed": final_disputed,
                        "valid_from": utc_str,
                        "version": new_ver,
                    }
                )
            self._edge_versions[eid] = new_ver
            if audit_change:
                self.audit.append(
                    "GRAPH_EDGE_UPDATED",
                    object_type="kg_edge",
                    object_id=eid,
                    payload={"src": src, "rel": rel, "dst": dst, "confidence": final_conf, "method": method},
                    sim_time=sim_now,
                )
            return eid, "UPDATED"

        if src not in self.g or dst not in self.g:
            return eid, None

        with get_connection(self.engine, write=True) as conn:
            conn.execute(
                kg_edge.insert(),
                {
                    "edge_id": eid,
                    "version": 1,
                    "src": src,
                    "dst": dst,
                    "rel": rel,
                    "confidence": conf,
                    "method": method,
                    "evidence_json": json.dumps(ev_dict, sort_keys=True, default=str, separators=(",", ":")),
                    "disputed": bool(disputed),
                    "valid_from": utc_str,
                    "valid_to": None,
                },
            )
        with self._lock:
            self.g.add_edge(
                src,
                dst,
                key=eid,
                edge_id=eid,
                rel=rel,
                confidence=conf,
                method=method,
                evidence=ev_dict,
                disputed=bool(disputed),
                valid_from=utc_str,
                version=1,
            )
        self._edge_versions[eid] = 1
        self._edge_keys[eid] = (src, dst, eid)
        if audit_change:
            self.audit.append(
                "GRAPH_EDGE_CREATED",
                object_type="kg_edge",
                object_id=eid,
                payload={"src": src, "rel": rel, "dst": dst, "confidence": conf, "method": method},
                sim_time=sim_now,
            )
        return eid, "CREATED"

    def close_edge(self, edge_id: str, *, sim_now: datetime) -> bool:
        """Close an active edge version by setting valid_to = sim_now."""
        key_tuple = self._edge_keys.get(edge_id)
        if key_tuple is None:
            return False
        src, dst, eid = key_tuple
        if not self.g.has_edge(src, dst, key=eid):
            return False
        utc_str = serialize_utc(ensure_utc(sim_now))
        with get_connection(self.engine, write=True) as conn:
            conn.execute(
                kg_edge.update()
                .where(and_(kg_edge.c.edge_id == edge_id, kg_edge.c.valid_to.is_(None)))
                .values(valid_to=utc_str)
            )
        with self._lock:
            self.g.remove_edge(src, dst, key=eid)
        self.audit.append(
            "GRAPH_EDGE_CLOSED",
            object_type="kg_edge",
            object_id=edge_id,
            payload={"src": src, "dst": dst},
            sim_time=sim_now,
        )
        return True

    def set_disputed(self, src: str, dst: str, rel: str, *, disputed: bool, sim_now: datetime) -> None:
        """Mark all active edges between src and dst with relation rel as disputed (CHALLENGE_EVIDENCE)."""
        if not self.g.has_edge(src, dst):
            return
        for eid, data in list(self.g[src][dst].items()):
            if data.get("rel") == rel:
                self.upsert_edge(
                    src,
                    dst,
                    rel,
                    float(data.get("confidence", 0.0)),
                    str(data.get("method", "combined")),
                    data.get("evidence", {}),
                    sim_now=sim_now,
                    disputed=disputed,
                    allow_lower_conf=True,
                )

    def is_signal_disputed(self, signal_id: str) -> bool:
        """Return whether a signal node or any of its outgoing INDICATES edges is marked disputed."""
        if signal_id in self._disputed_signals:
            return True
        if signal_id in self.g:
            if self.g.nodes[signal_id].get("props", {}).get("disputed"):
                return True
            for _, _, data in self.g.out_edges(signal_id, data=True):
                if data.get("rel") == "INDICATES" and data.get("disputed"):
                    return True
        return False

    def set_signal_disputed(self, signal_id: str, *, disputed: bool, sim_now: datetime) -> None:
        """Mark all INDICATES edges and signal node props originating from signal_id as disputed."""
        with self._lock:
            if disputed:
                self._disputed_signals.add(signal_id)
            else:
                self._disputed_signals.discard(signal_id)
        if signal_id not in self.g:
            return
        node_data = self.g.nodes[signal_id]
        new_props = dict(node_data.get("props", {}))
        if bool(new_props.get("disputed", False)) != bool(disputed):
            new_props["disputed"] = bool(disputed)
            self.upsert_node(
                signal_id,
                str(node_data.get("node_type", "Signal")),
                str(node_data.get("label", signal_id)),
                new_props,
                sim_now=sim_now,
                audit_change=False,
            )
        for _, dst, eid, data in list(self.g.out_edges(signal_id, keys=True, data=True)):
            if data.get("rel") == "INDICATES":
                self.upsert_edge(
                    signal_id,
                    dst,
                    "INDICATES",
                    float(data.get("confidence", 0.0)),
                    str(data.get("method", "combined")),
                    data.get("evidence", {}),
                    sim_now=sim_now,
                    disputed=disputed,
                    allow_lower_conf=True,
                )

    def get(self, node_id: str) -> dict[str, Any] | None:
        """Copy of one node's attributes, or None."""
        with self._lock:
            data = self.g.nodes.get(node_id)
            return dict(data) if data is not None else None

    def neighbours(self, node_id: str, *, rel: str | None = None, direction: str = "both") -> list[dict[str, Any]]:
        """Edges touching a node, with the node at the other end."""
        with self._lock:
            return self._neighbours(node_id, rel=rel, direction=direction)

    def _neighbours(self, node_id: str, *, rel: str | None, direction: str) -> list[dict[str, Any]]:
        if node_id not in self.g:
            return []
        out: list[dict[str, Any]] = []
        if direction in ("out", "both"):
            for _, dst, eid, data in self.g.out_edges(node_id, keys=True, data=True):
                if rel is None or data.get("rel") == rel:
                    out.append({"direction": "out", "other": dst, "edge_id": eid, **data})
        if direction in ("in", "both"):
            for src, _, eid, data in self.g.in_edges(node_id, keys=True, data=True):
                if rel is None or data.get("rel") == rel:
                    out.append({"direction": "in", "other": src, "edge_id": eid, **data})
        return out

    def as_of(self, t: datetime) -> nx.MultiDiGraph:
        """Return a historical MultiDiGraph view containing node/edge versions active at t."""
        t_str = serialize_utc(ensure_utc(t))
        sub = nx.MultiDiGraph()
        with get_connection(self.engine) as conn:
            nodes = conn.execute(
                select(kg_node)
                .where(
                    and_(
                        kg_node.c.valid_from <= t_str,
                        (kg_node.c.valid_to.is_(None) | (kg_node.c.valid_to > t_str)),
                    )
                )
                .order_by(kg_node.c.node_id, kg_node.c.version)
            ).mappings().all()
            edges = conn.execute(
                select(kg_edge)
                .where(
                    and_(
                        kg_edge.c.valid_from <= t_str,
                        (kg_edge.c.valid_to.is_(None) | (kg_edge.c.valid_to > t_str)),
                    )
                )
                .order_by(kg_edge.c.edge_id, kg_edge.c.version)
            ).mappings().all()

        for n in nodes:
            sub.add_node(
                str(n["node_id"]),
                node_type=n["node_type"],
                label=n["label"],
                props=json.loads(n["props_json"]),
                valid_from=n["valid_from"],
                version=int(n["version"]),
            )
        for e in edges:
            src, dst = str(e["src"]), str(e["dst"])
            if src in sub and dst in sub:
                sub.add_edge(
                    src,
                    dst,
                    key=str(e["edge_id"]),
                    edge_id=str(e["edge_id"]),
                    rel=e["rel"],
                    confidence=float(e["confidence"]),
                    method=e["method"],
                    evidence=json.loads(e["evidence_json"]),
                    disputed=bool(e["disputed"]),
                    valid_from=e["valid_from"],
                    version=int(e["version"]),
                )
        return sub

    def stats(self, as_of: datetime | None = None) -> dict[str, Any]:
        """Return node counts by type and edge counts by relation/method."""
        if as_of is not None:
            return self._count(self.as_of(as_of))
        with self._lock:
            return self._count(self.g)

    @staticmethod
    def _count(graph: nx.MultiDiGraph) -> dict[str, Any]:
        node_types: dict[str, int] = {}
        for _, data in graph.nodes(data=True):
            nt = str(data.get("node_type", "Unknown"))
            node_types[nt] = node_types.get(nt, 0) + 1
        edge_rels: dict[str, int] = {}
        edge_methods: dict[str, int] = {}
        for _, _, data in graph.edges(data=True):
            rel = str(data.get("rel", "UNKNOWN"))
            meth = str(data.get("method", "unknown"))
            edge_rels[rel] = edge_rels.get(rel, 0) + 1
            edge_methods[meth] = edge_methods.get(meth, 0) + 1
        return {
            "total_nodes": graph.number_of_nodes(),
            "total_edges": graph.number_of_edges(),
            "nodes_by_type": dict(sorted(node_types.items())),
            "edges_by_rel": dict(sorted(edge_rels.items())),
            "edges_by_method": dict(sorted(edge_methods.items())),
        }
