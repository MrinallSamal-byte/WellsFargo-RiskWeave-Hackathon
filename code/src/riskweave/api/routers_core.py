"""Routers for meta, config, simulation control, SSE stream, and ingestion (PLAN.md §21)."""

from __future__ import annotations

import asyncio
import csv
import io
import json
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from riskweave import __version__
from riskweave.api.deps import (
    get_actor_context,
    get_container,
    get_services,
    parse_optional_dt,
    require_admin,
    require_not_warming_up,
)
from riskweave.errors import IngestError, PayloadTooLargeError, ValidationDomainError
from riskweave.models.common import ActorRole, SourceType, serialize_utc

router = APIRouter(prefix="/api", tags=["core"])

MAX_INGEST_RECORDS = 5000
MAX_JSON_BYTES = 5 * 1024 * 1024
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_RECORDS = 50_000


class ResetRequest(BaseModel):
    dataset: str = "synthetic"
    seed: int = 42


class StepRequest(BaseModel):
    ticks: int = Field(default=1, ge=1, le=70)


class RunUntilRequest(BaseModel):
    until: str


class PlayRequest(BaseModel):
    seconds_per_tick: float = Field(default=1.0, ge=0.2, le=10.0)


class IngestRecordsRequest(BaseModel):
    source_type: SourceType
    records: list[dict[str, Any]]
    process_now: bool = False


@router.get("/meta")
async def get_meta(request: Request) -> dict[str, Any]:
    """Version, simulation position and record counts shown in the header and charts."""
    c = get_container(request)
    services = get_services(request)
    repos = services["repos"]
    stats = services["store"].stats()
    llm_ok, llm_fail = repos["llm"].counts()
    return {
        "version": __version__,
        "engine_version": __version__,
        "config_hash": c.config_hash,
        "config_warnings": c.config_warnings,
        "llm_provider": c.settings.LLM_PROVIDER,
        "llm_model": c.settings.LLM_MODEL,
        "dataset": services["runner"].dataset_name,
        "warming_up": c.warming_up,
        "counts": {
            "signals": repos["signal"].count(),
            "telemetry_points": repos["timeseries"].count(),
            "quarantined": len(repos["raw"].list_quarantined(limit=1000)),
            "graph_nodes": stats["total_nodes"],
            "graph_edges": stats["total_edges"],
            "insights": len(repos["insight"].list_all()),
        },
        "llm_calls": {"ok": llm_ok, "failed": llm_fail},
    }


@router.get("/config")
async def get_config(request: Request) -> dict[str, Any]:
    """Rules, taxonomy and action plans in use, with the configuration hash."""
    c = get_container(request)
    cfg_dir = Path(c.settings.CONFIG_DIR)
    tax_path = cfg_dir / "taxonomy.yaml"
    taxonomy = yaml.safe_load(tax_path.read_text(encoding="utf-8")) if tax_path.exists() else {}
    prompts = {}
    prompts_dir = cfg_dir / "prompts"
    if prompts_dir.exists():
        for p in sorted(prompts_dir.glob("*.md")):
            prompts[p.stem] = p.read_text(encoding="utf-8")
    plans_path = cfg_dir / "action_plans.yaml"
    action_plans = yaml.safe_load(plans_path.read_text(encoding="utf-8")) if plans_path.exists() else {}
    return {
        "config_hash": c.config_hash,
        "rules": c.rules,
        "taxonomy": taxonomy,
        "action_plans": action_plans,
        "prompts": prompts,
        "safeguards": (
            "LLM is optional and never decides scores, states, or gates. "
            "All LLM outputs undergo strict [SIG-...] citation, numeric, and autonomous-phrase validation."
        ),
    }


@router.get("/sim/state")
async def get_sim_state(request: Request) -> dict[str, Any]:
    """Current simulated date and replay status."""
    c = get_container(request)
    services = get_services(request)
    return services["runner"].state(warming_up=c.warming_up).model_dump(mode="json")


@router.post("/sim/reset")
async def sim_reset(
    body: ResetRequest,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(require_admin),
) -> dict[str, Any]:
    """Clear run data and return to the first day. The audit log is kept."""
    require_not_warming_up(request)
    c = get_container(request)
    services = get_services(request)
    if body.dataset != "synthetic":
        raise ValidationDomainError("Unknown dataset name; allowed: synthetic", details={"dataset": body.dataset})
    state = await asyncio.to_thread(services["runner"].reset, seed=body.seed)
    c.sim_now = state.now
    return state.model_dump(mode="json")


@router.post("/sim/step")
async def sim_step(
    body: StepRequest,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Advance a number of days."""
    require_not_warming_up(request)
    c = get_container(request)
    services = get_services(request)
    summaries = await asyncio.to_thread(services["runner"].step, body.ticks)
    c.sim_now = services["runner"].clock.now
    return {
        "state": services["runner"].state().model_dump(mode="json"),
        "summaries": [s.model_dump(mode="json") for s in summaries],
    }


@router.post("/sim/run")
async def sim_run_until(
    body: RunUntilRequest,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Replay up to a date."""
    require_not_warming_up(request)
    c = get_container(request)
    services = get_services(request)
    target = parse_optional_dt(body.until)
    if target is None:
        raise ValidationDomainError("Missing target timestamp 'until'")
    summaries = await asyncio.to_thread(services["runner"].run_until, target)
    c.sim_now = services["runner"].clock.now
    return {
        "state": services["runner"].state().model_dump(mode="json"),
        "summaries": [s.model_dump(mode="json") for s in summaries],
    }


@router.post("/sim/play")
async def sim_play(
    body: PlayRequest,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Advance one day at a time until paused."""
    require_not_warming_up(request)
    services = get_services(request)
    state = await services["runner"].play(body.seconds_per_tick)
    return state.model_dump(mode="json")


@router.post("/sim/pause")
async def sim_pause(
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Pause the replay."""
    services = get_services(request)
    state = await services["runner"].pause()
    return state.model_dump(mode="json")


@router.get("/stream")
async def stream_events(request: Request) -> EventSourceResponse:
    """Live server-sent events so open screens refresh."""
    services = get_services(request)
    broadcaster = services["broadcaster"]
    q = broadcaster.subscribe()

    async def event_gen():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield {"event": msg["event"], "data": json.dumps(msg["data"], default=str)}
                except asyncio.TimeoutError:
                    yield {"event": "heartbeat", "data": "{}"}
        finally:
            broadcaster.unsubscribe(q)

    return EventSourceResponse(event_gen())


@router.post("/ingest/records")
async def ingest_records(
    body: IngestRecordsRequest,
    request: Request,
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Add records as JSON: stored and linked at once, scored at the next day step."""
    require_not_warming_up(request)
    content_len = request.headers.get("content-length")
    if content_len and int(content_len) > MAX_JSON_BYTES:
        raise PayloadTooLargeError("JSON ingest payload exceeds 5 MB limit")
    if len(body.records) > MAX_INGEST_RECORDS:
        raise PayloadTooLargeError(f"Batch exceeds max {MAX_INGEST_RECORDS} records")

    services = get_services(request)
    runner = services["runner"]
    sim_now = runner.clock.now
    if str(body.source_type) not in services["ingest"].mappings:
        raise ValidationDomainError(f"Unknown source_type: {body.source_type}")

    if body.process_now:
        res = await asyncio.to_thread(
            runner.exclusively,
            lambda: runner.pipeline.submit_live(body.source_type, body.records, runner.clock.now),
        )
        return _ingest_response(res)

    await asyncio.to_thread(
        runner.exclusively,
        lambda: runner.pipeline.queue.push(body.source_type, body.records, default_available_at=sim_now),
    )
    return {
        "queued": len(body.records),
        "accepted": len(body.records),
        "quarantined": [],
        "duplicates": 0,
        "scheduled_for_tick": serialize_utc(sim_now),
    }


def _ingest_response(res: Any) -> dict[str, Any]:
    """Counts for the caller; telemetry readings count as accepted records but have no signal ids."""
    return {
        "accepted": len(res.accepted_ids) + res.telemetry_rows,
        "accepted_ids": res.accepted_ids,
        "quarantined": [q.model_dump(mode="json") for q in res.quarantined],
        "duplicates": res.duplicates,
        "scored": "at the next simulated day",
    }


@router.post("/ingest/upload")
async def ingest_upload_csv(
    request: Request,
    source_type: str = Form(...),
    file: UploadFile = File(...),
    _actor: tuple[str, ActorRole] = Depends(get_actor_context),
) -> dict[str, Any]:
    """Add records from a CSV file: stored and linked at once, scored at the next day step."""
    require_not_warming_up(request)
    services = get_services(request)
    try:
        st = SourceType(source_type)
    except ValueError as exc:
        raise ValidationDomainError(f"Unknown source_type: {source_type}") from exc
    if str(st) not in services["ingest"].mappings:
        raise ValidationDomainError(f"No mapping for source_type: {source_type}")

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise PayloadTooLargeError("CSV upload exceeds 20 MB limit")

    try:
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1252")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise IngestError("CSV file missing header row")
        reader.fieldnames = [h.strip() if h is not None else h for h in reader.fieldnames]
        rows = [
            r
            for r in reader
            if any(
                any(str(x).strip() for x in v) if isinstance(v, list) else str(v or "").strip()
                for v in r.values()
            )
        ]
    except IngestError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise IngestError(f"Malformed CSV upload: {exc}") from exc

    if len(rows) > MAX_UPLOAD_RECORDS:
        raise PayloadTooLargeError(f"CSV upload exceeds max {MAX_UPLOAD_RECORDS} rows")

    runner = services["runner"]
    res = await asyncio.to_thread(
        runner.exclusively, lambda: runner.pipeline.submit_live(st, rows, runner.clock.now)
    )
    return _ingest_response(res)


@router.get("/ingest/quarantine")
async def get_quarantine(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    """Records set aside at ingest, with the reasons."""
    services = get_services(request)
    items = services["repos"]["raw"].list_quarantined(limit=limit)
    return {"items": [r.model_dump(mode="json") for r in items]}
