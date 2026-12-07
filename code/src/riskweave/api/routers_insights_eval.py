"""Routers for insights, explainability, review actions, audit trail, and evaluation (PLAN.md §21)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from riskweave.api.deps import (
    get_actor_context,
    get_container,
    get_services,
    parse_optional_dt,
    require_admin,
    validate_safe_id,
)
from riskweave.audit.verify import verify_chain
from riskweave.errors import NotFoundError, ValidationDomainError
from riskweave.explain.export import export_insight_html, export_insight_zip
from riskweave.explain.narrative_llm import generate_llm_narrative
from riskweave.explain.sensitivity import compute_loo_sensitivity
from riskweave.explain.timeline import build_timeline
from riskweave.graph.paths import evidence_subgraph
from riskweave.models.common import ActorRole, serialize_utc
from riskweave.models.review import ReviewActionRequest

router = APIRouter(prefix="/api", tags=["insights-governance"])


@router.get("/insights")
async def list_insights(
    request: Request,
    state: str | None = None,
    review_status: str | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """Raised risks, filtered by state, review status or kind."""
    services = get_services(request)
    items = services["repos"]["insight"].list_all(
        state=state, review_status=review_status, kind=kind
    )
    return {"items": [i.model_dump(mode="json", by_alias=True) for i in items]}


@router.get("/insights/{insight_id}")
async def get_insight(
    insight_id: str,
    request: Request,
    version: int | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """One raised risk with its evidence and reasoning; an earlier version on request."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    ins = services["repos"]["insight"].get(
        insight_id, version=version, as_of=parse_optional_dt(as_of)
    )
    if ins is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    return ins.model_dump(mode="json", by_alias=True)


@router.get("/insights/{insight_id}/versions")
async def get_insight_versions(insight_id: str, request: Request) -> dict[str, Any]:
    """All saved versions of one risk."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    versions = services["repos"]["insight"].list_versions(insight_id)
    if not versions:
        raise NotFoundError(f"Insight {insight_id} not found")
    return {"items": [v.model_dump(mode="json", by_alias=True) for v in versions]}


@router.get("/insights/{insight_id}/timeline")
async def get_insight_timeline(insight_id: str, request: Request) -> dict[str, Any]:
    """Records and score over time for one risk."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    payload = build_timeline(
        insight_id=insight_id,
        insight_repo=services["repos"]["insight"],
        hyp_repo=services["repos"]["hypothesis"],
        signal_repo=services["repos"]["signal"],
        episode_repo=services["repos"]["episode"],
        graph=services["store"].read_view(),
        temporal=services["temporal"],
        rules=services["rules"],
    )
    if payload is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    return payload.model_dump(mode="json")


@router.get("/insights/{insight_id}/graph")
async def get_insight_graph(insight_id: str, request: Request) -> dict[str, Any]:
    """The part of the knowledge graph behind one risk."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    ins = services["repos"]["insight"].get(insight_id)
    if ins is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    return evidence_subgraph(services["store"].read_view().g, ins)


@router.get("/insights/{insight_id}/sensitivity")
async def get_insight_sensitivity(insight_id: str, request: Request) -> dict[str, Any]:
    """How confidence changes when each record is left out."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    ins = services["repos"]["insight"].get(insight_id)
    if ins is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    sens = compute_loo_sensitivity(
        insight=ins,
        signal_repo=services["repos"]["signal"],
        graph=services["store"].read_view(),
        rules=services["rules"],
    )
    return sens.model_dump(mode="json")


@router.post("/insights/{insight_id}/narrative/regenerate", status_code=202)
async def regenerate_narrative(
    insight_id: str,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Rewrite the summary text; falls back to the template if the model is off or fails checks."""
    validate_safe_id(insight_id, "insight_id")
    c = get_container(request)
    services = get_services(request)
    ins = services["repos"]["insight"].get(insight_id)
    if ins is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    narrative = await asyncio.to_thread(
        generate_llm_narrative,
        insight=ins,
        client=services["llm_client"],
        audit=services["audit"],
        llm_repo=services["repos"]["llm"],
        config_dir=c.settings.CONFIG_DIR,
        timeout_s=c.settings.LLM_TIMEOUT_S,
    )
    runner = services["runner"]

    def _attach() -> None:
        # the insight may have moved on while the text was being written, so attach it to the newest version
        latest = services["repos"]["insight"].get(insight_id) or ins
        latest.narrative = narrative
        services["repos"]["insight"].save_version(latest, tick=runner.clock.now)

    await asyncio.to_thread(runner.exclusively, _attach)
    return {"insight_id": insight_id, "narrative": narrative.model_dump(mode="json")}


@router.get("/insights/{insight_id}/llm-calls")
async def list_insight_llm_calls(insight_id: str, request: Request) -> dict[str, Any]:
    """Language-model calls made for one risk, if any."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    return {"items": services["repos"]["llm"].list_for_insight(insight_id)}


@router.post("/insights/{insight_id}/actions")
async def apply_review_action(
    insight_id: str,
    body: ReviewActionRequest,
    request: Request,
    if_match: str | None = Header(default=None),
    actor_ctx: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Record a review decision: acknowledge, investigate, escalate, confirm, dismiss, reopen and others."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    actor, role = actor_ctx
    expected_ver = body.expected_version
    if expected_ver is None and if_match:
        try:
            expected_ver = int(if_match.strip().strip('"'))
        except ValueError as exc:
            raise ValidationDomainError(f"Invalid If-Match header: {if_match}") from exc
    req = body.model_copy(update={"expected_version": expected_ver})
    runner = services["runner"]
    updated = await asyncio.to_thread(
        runner.exclusively,
        lambda: services["review"].apply(insight_id, req, actor=actor, role=role, sim_now=runner.clock.now),
    )
    return updated.model_dump(mode="json", by_alias=True)


@router.get("/insights/{insight_id}/actions")
async def list_insight_actions(insight_id: str, request: Request) -> dict[str, Any]:
    """Review decisions taken on one risk."""
    validate_safe_id(insight_id, "insight_id")
    services = get_services(request)
    acts = services["repos"]["review"].list_for_insight(insight_id)
    return {"items": [a.model_dump(mode="json") for a in acts]}


@router.get("/insights/{insight_id}/export")
async def export_insight_pack(
    insight_id: str,
    request: Request,
    format: str = Query(default="html"),
    version: int | None = None,
) -> Response:
    """Evidence pack for one risk as HTML, ZIP with checksums, or JSON."""
    validate_safe_id(insight_id, "insight_id")
    fmt = format.lower().strip()
    if fmt not in {"html", "zip", "json"}:
        raise ValidationDomainError(f"Unsupported insight export format: {format}")

    services = get_services(request)
    ins = services["repos"]["insight"].get(insight_id, version=version)
    if ins is None:
        raise NotFoundError(f"Insight {insight_id} not found")

    sim_now = services["runner"].clock.now
    graph = services["store"].read_view()  # one consistent copy for the timeline and the subgraph
    actions = [a.model_dump(mode="json") for a in services["repos"]["review"].list_for_insight(insight_id)]
    audit_events = [e.model_dump(mode="json") for e in services["audit"].query(object_id=insight_id, limit=200)]
    timeline = build_timeline(
        insight_id=insight_id,
        insight_repo=services["repos"]["insight"],
        hyp_repo=services["repos"]["hypothesis"],
        signal_repo=services["repos"]["signal"],
        episode_repo=services["repos"]["episode"],
        graph=graph,
        temporal=services["temporal"],
        rules=services["rules"],
    )

    services["audit"].append(
        "EXPORT",
        object_type="insight",
        object_id=insight_id,
        payload={"format": fmt, "version": ins.version},
        sim_time=sim_now,
    )

    if fmt == "json":
        return JSONResponse(content=ins.model_dump(mode="json", by_alias=True))

    if fmt == "html":
        html_doc = export_insight_html(
            ins,
            actions=actions,
            audit_events=audit_events,
            timeline=timeline,
        )
        return HTMLResponse(
            content=html_doc,
            headers={"Content-Disposition": f'inline; filename="{insight_id}-v{ins.version}.html"'},
        )

    raw_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    raw_repo = services["repos"]["raw"]
    for ev in ins.evidence[:500]:
        key = (str(ev.source_type), ev.source_record_id)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        for rr in raw_repo.find_by_key(*key):
            raw_rows.append(rr.model_dump(mode="json"))

    graph_payload = evidence_subgraph(graph.g, ins)
    zip_bytes = export_insight_zip(
        ins,
        raw_records=raw_rows,
        actions=actions,
        audit_events=audit_events,
        graph_payload=graph_payload,
        timeline=timeline,
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{insight_id}-v{ins.version}-pack.zip"'},
    )


@router.get("/audit")
async def list_audit(
    request: Request,
    object_id: str | None = None,
    event_type: str | None = None,
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=200, ge=1, le=2000),
    latest: bool = False,
    run: str = Query(default="all", pattern="^(all|current)$"),
) -> dict[str, Any]:
    """Audit entries, filtered by object or event type; newest first on request.

    ``run=current`` keeps only the current replay (from its latest SIM_RESET); the log itself always keeps everything."""
    services = get_services(request)
    min_seq = services["audit"].last_seq("SIM_RESET") if run == "current" else None
    events = services["audit"].query(
        min_seq=min_seq,
        latest=latest,
        object_id=object_id,
        event_type=event_type,
        since=parse_optional_dt(from_ts),
        until=parse_optional_dt(to_ts),
        limit=limit,
    )
    return {"items": [e.model_dump(mode="json") for e in events]}


@router.get("/audit/verify")
async def verify_audit(request: Request) -> dict[str, Any]:
    """Recompute the hash chain and report the first broken entry, if any."""
    services = get_services(request)
    return verify_chain(services["engine"]).model_dump(mode="json")


@router.get("/audit/export")
async def export_audit(request: Request, format: str = "jsonl") -> Response:
    """Download the whole audit chain as JSON lines."""
    services = get_services(request)
    if format != "jsonl":
        raise ValidationDomainError(f"Unsupported audit export format: {format}")
    content = services["audit"].export_jsonl()
    return Response(content=content, media_type="application/x-ndjson")


@router.post("/eval/run")
async def run_evaluation_endpoint(
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(require_admin),
) -> dict[str, Any]:
    """Replay the data in a separate database and score it against the answer sheet."""
    c = get_container(request)
    services = get_services(request)
    started = serialize_utc(datetime.now(timezone.utc))

    def _run_isolated() -> dict[str, Any]:
        from riskweave.evaluation.harness import run_isolated_evaluation

        with tempfile.TemporaryDirectory() as td:
            return run_isolated_evaluation(
                dataset_dir=c.settings.DATASET_DIR,
                config_dir=c.settings.CONFIG_DIR,
                db_path=Path(td) / "eval_isolated.db",
            )

    payload = await asyncio.to_thread(_run_isolated)
    finished = serialize_utc(datetime.now(timezone.utc))
    run_id = f"EVAL-{uuid.uuid4().hex[:8]}"
    services["repos"]["eval"].save(
        {
            "run_id": run_id,
            "started": started,
            "finished": finished,
            "dataset": services["runner"].dataset_name,
            "results_json": json.dumps(payload, default=str),
            "metrics_json": json.dumps(payload["metrics"], default=str),
        }
    )
    services["audit"].append(
        "EVALUATION_RUN",
        object_type="evaluation",
        object_id=run_id,
        payload=payload["metrics"],
        sim_time=services["runner"].clock.now,
    )
    return {"run_id": run_id, **payload}


@router.get("/eval/report")
async def get_eval_report(request: Request) -> dict[str, Any]:
    """The most recent evaluation result."""
    services = get_services(request)
    latest = services["repos"]["eval"].latest()
    if latest is None:
        return {"run_id": None, "results": None, "markdown": "No evaluation run recorded yet."}
    results = json.loads(latest["results_json"])
    return {
        "run_id": latest["run_id"],
        "started": latest["started"],
        "finished": latest["finished"],
        "results": results,
        "markdown": results.get("markdown", ""),
    }
