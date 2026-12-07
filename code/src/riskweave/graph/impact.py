"""Impact and blast-radius traversal over the temporal Knowledge Graph (RW-01)."""

from __future__ import annotations

from collections import deque
from typing import Any

import networkx as nx

DEFAULT_CRIT_WEIGHTS = {"1": 1.0, "2": 0.7, "3": 0.4, "4": 0.2}


def compute_blast_radius(
    g: nx.MultiDiGraph,
    entity_id: str,
    *,
    rules: dict[str, Any] | None = None,
    depth: int = 4,
) -> dict[str, Any]:
    """Traverse reverse DEPENDS_ON, SUPPORTS, OWNS, and OPERATES_ON edges to compute blast radius."""
    if entity_id not in g:
        return {
            "entity_id": entity_id,
            "found": False,
            "score": 0.0,
            "note": "Entity not found in Knowledge Graph",
            "impacted_apps": [],
            "critical_processes": [],
            "owners": [],
            "controls_at_risk": [],
            "ranked": [],
            "graph": {"nodes": [], "edges": []},
        }

    imp_cfg = (rules or {}).get("impact", {})
    max_depth = min(max(1, int(depth)), int(imp_cfg.get("depth", 4)))
    crit_weights = imp_cfg.get("criticality_weights", DEFAULT_CRIT_WEIGHTS)

    # Reverse DEPENDS_ON traversal: who depends on me
    best_path_conf: dict[str, tuple[float, int]] = {entity_id: (1.0, 0)}
    q: deque[tuple[str, float, int]] = deque([(entity_id, 1.0, 0)])
    subgraph_nodes: set[str] = {entity_id}
    subgraph_edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(src: str, dst: str, rel: str, conf: float) -> None:
        key = (src, dst, rel)
        if key not in seen_edges:
            seen_edges.add(key)
            subgraph_edges.append({"src": src, "dst": dst, "rel": rel, "confidence": round(conf, 4)})

    while q:
        cur, prod, hop = q.popleft()
        if hop >= max_depth:
            continue
        for dependent, _, ed in sorted(g.in_edges(cur, data=True), key=lambda x: x[0]):
            if ed.get("rel") != "DEPENDS_ON":
                continue
            conf = float(ed.get("confidence", 1.0))
            next_prod = prod * conf
            subgraph_nodes.add(dependent)
            _add_edge(dependent, cur, "DEPENDS_ON", conf)
            prev = best_path_conf.get(dependent)
            if prev is None or next_prod > prev[0]:
                best_path_conf[dependent] = (next_prod, hop + 1)
                q.append((dependent, next_prod, hop + 1))

    impacted_apps: list[dict[str, Any]] = []
    processes_map: dict[str, dict[str, Any]] = {}
    owners_map: dict[str, dict[str, Any]] = {}
    controls_map: dict[str, dict[str, Any]] = {}
    ranked: list[dict[str, Any]] = []

    for nid, (p_conf, hop) in sorted(best_path_conf.items()):
        ndata = g.nodes.get(nid, {})
        props = ndata.get("props", {})
        crit_key = str(props.get("criticality", "2"))
        cw = float(crit_weights.get(crit_key, 0.7))
        node_score = round(p_conf * cw, 4)
        ntype = str(ndata.get("node_type", "Entity"))
        label = str(ndata.get("label", nid))
        unresolved = bool(props.get("unresolved") or ntype == "Unresolved")

        if nid != entity_id:
            item = {
                "id": nid,
                "name": label,
                "type": ntype,
                "hop": hop,
                "tier": "direct" if hop == 1 else "indirect",
                "criticality": props.get("criticality"),
                "score": node_score,
                "unresolved": unresolved,
            }
            ranked.append(item)
            if ntype == "Application":
                impacted_apps.append(item)

        # Traverse SUPPORTS -> BusinessProcess
        for _, dst, ed in g.out_edges(nid, data=True):
            if ed.get("rel") == "SUPPORTS":
                pdata = g.nodes.get(dst, {})
                p_props = pdata.get("props", {})
                conf = float(ed.get("confidence", 1.0))
                subgraph_nodes.add(dst)
                _add_edge(nid, dst, "SUPPORTS", conf)
                sc = round(p_conf * conf * float(crit_weights.get(str(p_props.get("criticality", "1")), 1.0)), 4)
                cur_p = processes_map.get(dst)
                if cur_p is None or sc > cur_p["score"]:
                    processes_map[dst] = {
                        "id": dst,
                        "name": str(pdata.get("label", dst)),
                        "rto_hours": p_props.get("rto_hours"),
                        "score": sc,
                    }

        # Traverse OWNS (OrgUnit -> entity)
        for owner_id, _, ed in g.in_edges(nid, data=True):
            if ed.get("rel") == "OWNS":
                odata = g.nodes.get(owner_id, {})
                subgraph_nodes.add(owner_id)
                _add_edge(owner_id, nid, "OWNS", float(ed.get("confidence", 1.0)))
                owners_map[owner_id] = {
                    "id": owner_id,
                    "name": str(odata.get("label", owner_id)),
                    "owns": sorted(set(owners_map.get(owner_id, {}).get("owns", [])) | {nid}),
                }

        # Traverse OPERATES_ON (Control -> entity)
        for ctrl_id, _, ed in g.in_edges(nid, data=True):
            if ed.get("rel") == "OPERATES_ON":
                cdata = g.nodes.get(ctrl_id, {})
                subgraph_nodes.add(ctrl_id)
                _add_edge(ctrl_id, nid, "OPERATES_ON", float(ed.get("confidence", 1.0)))
                controls_map[ctrl_id] = {
                    "id": ctrl_id,
                    "name": str(cdata.get("label", ctrl_id)),
                    "operates_on": sorted(set(controls_map.get(ctrl_id, {}).get("operates_on", [])) | {nid}),
                }

    # Add process owners as well
    for pid in list(processes_map.keys()):
        for owner_id, _, ed in g.in_edges(pid, data=True):
            if ed.get("rel") == "OWNS":
                odata = g.nodes.get(owner_id, {})
                subgraph_nodes.add(owner_id)
                _add_edge(owner_id, pid, "OWNS", float(ed.get("confidence", 1.0)))
                owners_map[owner_id] = {
                    "id": owner_id,
                    "name": str(odata.get("label", owner_id)),
                    "owns": sorted(set(owners_map.get(owner_id, {}).get("owns", [])) | {pid}),
                }

    impacted_apps.sort(key=lambda x: (-x["score"], x["id"]))
    critical_processes = sorted(processes_map.values(), key=lambda x: (-x["score"], x["id"]))
    owners = sorted(owners_map.values(), key=lambda x: x["id"])
    controls_at_risk = sorted(controls_map.values(), key=lambda x: x["id"])
    ranked.sort(key=lambda x: (-x["score"], x["hop"], x["id"]))

    total_score = round(
        max((p["score"] for p in critical_processes), default=max((a["score"] for a in impacted_apps), default=0.0)),
        4,
    )
    note = None
    if not impacted_apps and not critical_processes and len(best_path_conf) <= 1:
        note = "No downstream dependencies known (check the CMDB)."

    cy_nodes = [
        {
            "id": nid,
            "node_type": g.nodes.get(nid, {}).get("node_type", "Entity"),
            "label": g.nodes.get(nid, {}).get("label", nid),
            "is_origin": nid == entity_id,
        }
        for nid in sorted(subgraph_nodes)
    ]

    return {
        "entity_id": entity_id,
        "found": True,
        "score": total_score,
        "note": note,
        "impacted_apps": impacted_apps,
        "critical_processes": critical_processes,
        "owners": owners,
        "controls_at_risk": controls_at_risk,
        "ranked": ranked,
        "graph": {"nodes": cy_nodes, "edges": subgraph_edges},
    }


def insight_exposure(
    g: nx.MultiDiGraph,
    affected_entity_ids: list[str],
    *,
    rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate blast radius across top affected entities of an Insight."""
    proc_by_id: dict[str, dict[str, Any]] = {}
    app_by_id: dict[str, dict[str, Any]] = {}
    owner_by_id: dict[str, dict[str, Any]] = {}
    ctrl_by_id: dict[str, dict[str, Any]] = {}
    max_score = 0.0

    for eid in affected_entity_ids[:5]:
        res = compute_blast_radius(g, eid, rules=rules)
        max_score = max(max_score, float(res.get("score", 0.0)))
        for p in res.get("critical_processes", []):
            prev = proc_by_id.get(p["id"])
            if prev is None or p["score"] > prev["score"]:
                proc_by_id[p["id"]] = p
        for a in res.get("impacted_apps", []):
            prev = app_by_id.get(a["id"])
            if prev is None or a["score"] > prev["score"]:
                app_by_id[a["id"]] = a
        for o in res.get("owners", []):
            owner_by_id[o["id"]] = o
        for c in res.get("controls_at_risk", []):
            ctrl_by_id[c["id"]] = c

    return {
        "critical_processes": sorted(proc_by_id.values(), key=lambda x: (-x["score"], x["id"])),
        "impacted_apps": sorted(app_by_id.values(), key=lambda x: (-x["score"], x["id"])),
        "owners": sorted(owner_by_id.values(), key=lambda x: x["id"]),
        "controls_at_risk": sorted(ctrl_by_id.values(), key=lambda x: x["id"]),
        "score": round(max_score, 4),
    }
