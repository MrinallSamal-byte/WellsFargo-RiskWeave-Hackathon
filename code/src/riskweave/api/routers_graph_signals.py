"""Routers for signals, timeseries, Knowledge Graph, entities, and hypotheses (PLAN.md §21)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from riskweave.api.deps import get_services, parse_optional_dt, validate_safe_id
from riskweave.detection.control_advisor import compute_controls_assurance
from riskweave.errors import NotFoundError, ValidationDomainError
from riskweave.graph.asof import graph_view
from riskweave.graph.export import export_graph
from riskweave.graph.impact import compute_blast_radius
from riskweave.graph.paths import best_paths
from riskweave.graph.reasoning import link_info
from riskweave.temporal.data_health import compute_data_health

router = APIRouter(prefix="/api", tags=["signals-graph"])


@router.get("/signals")
async def list_signals(
    request: Request,
    type: str | None = None,
    entity: str | None = None,
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    q: str | None = None,
    flags: str | None = None,
    linked_fm: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    cursor: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Records visible at the current day, newest first, with filters."""
    services = get_services(request)
    sig_repo = services["repos"]["signal"]
    store = services["store"]
    sim_now = services["runner"].clock.now

    sigs = sig_repo.list_window(
        start=parse_optional_dt(from_ts),
        end=parse_optional_dt(to_ts) or sim_now,
        available_until=sim_now,
        source_type=type,
        entity_id=entity,
        q=q,
        flag=flags,
        limit=5000,
    )
    if linked_fm:
        validate_safe_id(linked_fm, "linked_fm")
        store = store.read_view()
        filtered = []
        for s in sigs:
            li = link_info(store, s.signal_id, linked_fm)
            if li is not None and li.confidence >= 0.30:
                filtered.append(s)
        sigs = filtered

    sigs.sort(key=lambda s: (s.event_time, s.signal_id), reverse=True)
    page = sigs[cursor : cursor + limit]
    next_cursor = cursor + limit if (cursor + limit) < len(sigs) else None
    return {
        "total": len(sigs),
        "next_cursor": next_cursor,
        "items": [s.model_dump(mode="json") for s in page],
    }


@router.get("/signals/{signal_id}")
async def get_signal_detail(signal_id: str, request: Request) -> dict[str, Any]:
    """One record with its links."""
    validate_safe_id(signal_id, "signal_id")
    services = get_services(request)
    sig = services["repos"]["signal"].get(signal_id)
    if sig is None:
        raise NotFoundError(f"Signal {signal_id} not found")
    raw_versions = services["repos"]["raw"].find_by_key(str(sig.source_type), sig.source_record_id)
    edges = services["store"].neighbours(signal_id)
    hyps = [
        h.hypothesis_id
        for h in services["repos"]["hypothesis"].latest_snapshots()
        if signal_id in h.evidence_ids
    ]
    return {
        "signal": sig.model_dump(mode="json"),
        "raw_versions": [r.model_dump(mode="json") for r in raw_versions],
        "edges": edges,
        "supporting_hypotheses": hyps,
    }


@router.get("/timeseries/series")
async def list_timeseries_series(request: Request) -> dict[str, Any]:
    """Available telemetry (entity_id, metric_id) series visible up to sim_now, with active episode counts."""
    services = get_services(request)
    sim_now = services["runner"].clock.now
    keys = services["repos"]["timeseries"].list_series_keys(available_until=sim_now)
    ep_counts: dict[tuple[str, str], int] = {}
    for ep in services["repos"]["episode"].list_all():
        if ep.kind == "ANOMALY" and ep.start <= sim_now:
            k = (ep.metric_or_key, ep.entity_id)
            ep_counts[k] = ep_counts.get(k, 0) + 1
    items = [
        {
            "entity_id": entity_id,
            "metric_id": metric_id,
            "episodes": ep_counts.get((metric_id, entity_id), 0),
        }
        for metric_id, entity_id in keys
    ]
    return {"items": items}


@router.get("/timeseries")
async def get_timeseries(
    request: Request,
    metric: str,
    entity: str,
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
) -> dict[str, Any]:
    """Telemetry for one metric and application with its normal range, episodes and gaps."""
    validate_safe_id(entity, "entity")
    services = get_services(request)
    sim_now = services["runner"].clock.now
    end_dt = parse_optional_dt(to_ts) or sim_now
    start_dt = parse_optional_dt(from_ts) or (end_dt - timedelta(days=21))
    view = services["temporal"].series_view(metric, entity, start_dt, end_dt)
    return view.model_dump(mode="json")


@router.get("/graph")
async def get_graph(
    request: Request,
    as_of: str | None = None,
    types: str | None = None,
    focus: str | None = None,
    depth: int = Query(default=2, ge=1, le=5),
    limit: int = Query(default=150, ge=1, le=500),
) -> dict[str, Any]:
    """The knowledge graph around a focus, optionally as it was on an earlier day."""
    services = get_services(request)
    if focus:
        validate_safe_id(focus, "focus")
    type_set = {t.strip() for t in types.split(",") if t.strip()} if types else None
    return graph_view(
        services["store"].read_view(),
        as_of=parse_optional_dt(as_of),
        types=type_set,
        focus=focus,
        depth=depth,
        limit=limit,
    )


@router.get("/graph/path")
async def get_graph_path(
    request: Request,
    from_id: str = Query(..., alias="from"),
    to_id: str = Query(..., alias="to"),
    k: int = Query(default=3, ge=1, le=10),
) -> dict[str, Any]:
    """Strongest paths between two nodes."""
    validate_safe_id(from_id, "from")
    validate_safe_id(to_id, "to")
    services = get_services(request)
    paths = best_paths(services["store"].read_view().g, [from_id], to_id, k=k)
    return {"paths": paths}


@router.get("/graph/stats")
async def get_graph_stats(request: Request, as_of: str | None = None) -> dict[str, Any]:
    """Number of graph nodes and links by type."""
    services = get_services(request)
    return services["store"].stats(as_of=parse_optional_dt(as_of))


@router.get("/graph/export")
async def export_graph_endpoint(
    request: Request,
    format: str = "json",
    as_of: str | None = None,
) -> Response:
    """Export the graph as JSON, GraphML or Cypher."""
    services = get_services(request)
    try:
        content, media_type = export_graph(
            services["store"].read_view(), fmt=format, as_of=parse_optional_dt(as_of)
        )
    except ValueError as exc:
        raise ValidationDomainError(str(exc)) from exc
    return Response(content=content, media_type=media_type)


@router.get("/entities")
async def list_entities(request: Request, type: str | None = None) -> dict[str, Any]:
    """Applications, processes, vendors, controls and other reference entities."""
    services = get_services(request)
    ents = services["repos"]["reference"].list_all(entity_type=type)
    return {"items": [e.model_dump(mode="json") for e in ents]}


@router.get("/entities/{entity_id}")
async def get_entity_detail(entity_id: str, request: Request) -> dict[str, Any]:
    """One entity with its links and recent records."""
    validate_safe_id(entity_id, "entity_id")
    services = get_services(request)
    ref_ent = services["repos"]["reference"].get(entity_id)
    node = services["store"].get(entity_id)
    if ref_ent is None and node is None:
        raise NotFoundError(f"Entity {entity_id} not found")
    sim_now = services["runner"].clock.now
    sigs = services["repos"]["signal"].list_window(
        end=sim_now, available_until=sim_now, entity_id=entity_id, limit=200
    )
    return {
        "entity": ref_ent.model_dump(mode="json") if ref_ent else {"entity_id": entity_id, **(node or {})},
        "neighbours": services["store"].neighbours(entity_id),
        "signals": [s.model_dump(mode="json") for s in sigs],
    }


@router.get("/entities/{entity_id}/impact")
async def get_entity_impact(
    entity_id: str,
    request: Request,
    depth: int = Query(default=4, ge=1, le=5),
    as_of: str | None = None,
) -> dict[str, Any]:
    """Blast radius: what depends on an application, vendor, control or process."""
    validate_safe_id(entity_id, "entity_id")
    services = get_services(request)
    store = services["store"]
    dt = parse_optional_dt(as_of)
    g = store.as_of(dt) if dt is not None else store.read_view().g
    res = compute_blast_radius(g, entity_id, rules=services["rules"], depth=depth)
    if not res.get("found"):
        raise NotFoundError(f"Entity {entity_id} not found")
    return res


@router.get("/entities/{entity_id}/profile")
async def get_entity_profile(
    entity_id: str,
    request: Request,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Entity 360 profile: metadata, connections, blast radius, controls, risks, telemetry, and signals."""
    validate_safe_id(entity_id, "entity_id")
    services = get_services(request)
    sim_now = services["runner"].clock.now
    dt = parse_optional_dt(as_of) or sim_now
    view_store = services["store"].read_view()
    g = view_store.as_of(dt) if as_of else view_store.g
    ref_ent = services["repos"]["reference"].get(entity_id)
    node_data = dict(g.nodes[entity_id]) if entity_id in g else view_store.get(entity_id)
    if ref_ent is None and node_data is None:
        raise NotFoundError(f"Entity {entity_id} not found")

    ent_dict = (
        ref_ent.model_dump(mode="json")
        if ref_ent
        else {"entity_id": entity_id, "entity_type": node_data.get("node_type", "Entity"), "name": node_data.get("label", entity_id), "attributes": node_data.get("props", {})}
    )
    node_type = str(ent_dict.get("entity_type") or (node_data or {}).get("node_type") or "")

    def _node_ref(nid: str, rel: str) -> dict[str, Any]:
        nd = g.nodes.get(nid, {})
        return {
            "id": nid,
            "name": str(nd.get("label", nid)),
            "type": str(nd.get("node_type", "Entity")),
            "rel": rel,
        }

    owners: list[dict[str, Any]] = []
    upstream: list[dict[str, Any]] = []
    downstream: list[dict[str, Any]] = []
    seen_rel: set[tuple[str, str, str]] = set()
    if entity_id in g:
        for src, _, ed in g.in_edges(entity_id, data=True):
            rel = str(ed.get("rel", ""))
            nd = g.nodes.get(src, {})
            ntype = str(nd.get("node_type", ""))
            if ntype == "Signal" or src.startswith("SIG-"):
                continue
            key = ("in", src, rel)
            if key in seen_rel:
                continue
            seen_rel.add(key)
            item = _node_ref(src, rel)
            if rel == "OWNS":
                owners.append(item)
            else:
                downstream.append(item)
        for _, dst, ed in g.out_edges(entity_id, data=True):
            rel = str(ed.get("rel", ""))
            nd = g.nodes.get(dst, {})
            ntype = str(nd.get("node_type", ""))
            if ntype == "Signal" or dst.startswith("SIG-"):
                continue
            key = ("out", dst, rel)
            if key in seen_rel:
                continue
            seen_rel.add(key)
            upstream.append(_node_ref(dst, rel))

    impact: dict[str, Any] | None = None
    if node_type in {"Application", "Vendor", "Control", "Process"}:
        res = compute_blast_radius(g, entity_id, rules=services["rules"], depth=4)
        if res.get("found"):
            impact = res

    assurance = compute_controls_assurance(
        view_store,
        services["repos"]["reference"],
        services["repos"]["signal"],
        sim_now=dt,
        rules=services["rules"],
    )
    controls = [
        c
        for c in assurance.get("controls", [])
        if c["control_id"] == entity_id
        or c.get("owner_ou") == entity_id
        or entity_id in (c.get("operates_on") or [])
        or entity_id in (c.get("mitigates") or [])
    ]

    hyp_repo = services["repos"]["hypothesis"]
    hyps = [
        h
        for h in hyp_repo.list_hypotheses()
        if entity_id in h.scope_entities or h.failure_mode_id == entity_id
    ]
    trend_by_day: dict[str, float] = {}
    matching_snaps: list[dict[str, Any]] = []
    for h in hyps:
        hist = [s for s in hyp_repo.history(h.hypothesis_id) if s.tick <= dt]
        if not hist:
            continue
        latest = hist[-1]
        matching_snaps.append(latest.model_dump(mode="json"))
        for s in hist:
            d = s.tick.date().isoformat()
            trend_by_day[d] = max(trend_by_day.get(d, 0.0), float(s.p_mid))
    matching_snaps.sort(key=lambda s: (-float(s["p_mid"]), s["hypothesis_id"]))

    insights = []
    for ins_head in services["repos"]["insight"].list_all():
        ins_ver = services["repos"]["insight"].get(ins_head.insight_id, as_of=dt) if as_of else ins_head
        if ins_ver is None or ins_ver.timing.as_of > dt:
            continue
        if any(e.id == entity_id for e in ins_ver.affected_entities) or (
            ins_ver.failure_mode is not None and ins_ver.failure_mode.id == entity_id
        ):
            insights.append(ins_ver.model_dump(mode="json", by_alias=True))

    all_sigs = services["repos"]["signal"].list_window(end=dt, available_until=dt)
    graph_sig_ids: set[str] = set()
    if entity_id in g:
        for src, _ in g.in_edges(entity_id):
            if src.startswith("SIG-"):
                graph_sig_ids.add(src)
        for _, dst in g.out_edges(entity_id):
            if dst.startswith("SIG-"):
                graph_sig_ids.add(dst)

    matched_sigs = []
    by_source: dict[str, int] = {}
    for s in all_sigs:
        if s.retracted:
            continue
        refs = {eid for lst in s.entity_refs.values() for eid in lst}
        if entity_id in refs or s.signal_id in graph_sig_ids:
            matched_sigs.append(s)
            st = str(s.source_type)
            by_source[st] = by_source.get(st, 0) + 1
    matched_sigs.sort(key=lambda s: (s.event_time, s.signal_id), reverse=True)

    series_keys = services["repos"]["timeseries"].list_series_keys(available_until=dt)
    ep_counts: dict[str, int] = {}
    for ep in services["repos"]["episode"].list_all(entity_id=entity_id):
        if ep.kind == "ANOMALY" and ep.start <= dt:
            ep_counts[ep.metric_or_key] = ep_counts.get(ep.metric_or_key, 0) + 1
    telemetry_series = [
        {"entity_id": eid, "metric_id": mid, "episodes": ep_counts.get(mid, 0)}
        for mid, eid in series_keys
        if eid == entity_id
    ]

    return {
        "as_of": dt.isoformat().replace("+00:00", "Z"),
        "entity": ent_dict,
        "owners": owners,
        "upstream": upstream,
        "downstream": downstream,
        "impact": impact,
        "controls": controls,
        "hypotheses": matching_snaps,
        "insights": insights,
        "risk_trend": [{"date": d, "max_p_mid": round(v, 4)} for d, v in sorted(trend_by_day.items())],
        "telemetry_series": telemetry_series,
        "signal_total": len(matched_sigs),
        "signal_by_source": [{"key": k, "count": v} for k, v in sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0]))],
        "signals": [s.model_dump(mode="json") for s in matched_sigs[:100]],
    }


@router.get("/controls/assurance")
@router.get("/controls/health")
async def get_controls_assurance(request: Request, as_of: str | None = None) -> dict[str, Any]:
    """Each control's last test, recent evidence pressure and warning flags, plus coverage gaps."""
    services = get_services(request)
    dt = parse_optional_dt(as_of) or services["runner"].clock.now
    return compute_controls_assurance(
        services["store"].read_view(),
        services["repos"]["reference"],
        services["repos"]["signal"],
        sim_now=dt,
        rules=services["rules"],
    )


@router.get("/data-health")
async def get_data_health(request: Request, as_of: str | None = None) -> dict[str, Any]:
    """How late, quiet or unusual in volume each feed is."""
    services = get_services(request)
    dt = parse_optional_dt(as_of) or services["runner"].clock.now
    return compute_data_health(
        raw_repo=services["repos"]["raw"],
        signal_repo=services["repos"]["signal"],
        timeseries_repo=services["repos"]["timeseries"],
        as_of=dt,
        rules=services["rules"],
    )


@router.get("/hypotheses")
async def list_hypotheses(request: Request) -> dict[str, Any]:
    """Every possible risk being scored, including those below the alert level."""
    services = get_services(request)
    snaps = services["repos"]["hypothesis"].latest_snapshots()
    snaps.sort(key=lambda s: (-s.p_mid, s.hypothesis_id))
    return {"items": [s.model_dump(mode="json") for s in snaps]}


@router.get("/hypotheses/{hypothesis_id}/history")
async def get_hypothesis_history(hypothesis_id: str, request: Request) -> dict[str, Any]:
    """Day-by-day scores and states of one hypothesis."""
    validate_safe_id(hypothesis_id, "hypothesis_id")
    services = get_services(request)
    hyp = services["repos"]["hypothesis"].get_hypothesis(hypothesis_id)
    if hyp is None:
        raise NotFoundError(f"Hypothesis {hypothesis_id} not found")
    hist = services["repos"]["hypothesis"].history(hypothesis_id)
    return {
        "hypothesis_id": hypothesis_id,
        "failure_mode_id": hyp.failure_mode_id,
        "scope_key": hyp.scope_key,
        "history": [s.model_dump(mode="json") for s in hist],
    }
