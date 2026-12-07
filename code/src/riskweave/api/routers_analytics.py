"""Read-only advisory outlook and chart aggregates (ADR-008, PLAN.md §21, §22). Nothing here changes state."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from riskweave.api.deps import get_container, get_services
from riskweave.explain.analytics import audit_overview, signal_overview
from riskweave.explain.outlook import build_outlooks, track_record

router = APIRouter(prefix="/api")


def _enabled(request: Request) -> bool:
    return bool(get_container(request).rules.get("features", {}).get("risk_outlook", False))


def _histories(services: dict[str, Any], hypothesis_ids: list[str]) -> dict[str, Any]:
    repo = services["repos"]["hypothesis"]
    return {hid: repo.history(hid) for hid in sorted(set(hypothesis_ids))}


@router.get("/risk/outlook")
async def get_risk_outlook(request: Request) -> dict[str, Any]:
    """Advisory score and forecast for every current insight."""
    services = get_services(request)
    if not _enabled(request):
        return {"enabled": False, "items": []}
    insights = services["repos"]["insight"].list_all()
    payload = build_outlooks(
        insights,
        _histories(services, [i.hypothesis_id for i in insights]),
        sim_now=services["runner"].clock.now,
        rules=services["rules"],
    )
    return {"enabled": True, **payload}


@router.get("/risk/track-record")
async def get_forecast_track_record(request: Request) -> dict[str, Any]:
    """How past forecasts in this replay compared with what happened."""
    services = get_services(request)
    if not _enabled(request):
        return {"enabled": False}
    ids = [h.hypothesis_id for h in services["repos"]["hypothesis"].list_hypotheses()]
    payload = track_record(_histories(services, ids), sim_now=services["runner"].clock.now, rules=services["rules"])
    return {"enabled": True, **payload}


@router.get("/analytics/overview")
async def get_analytics_overview(request: Request) -> dict[str, Any]:
    """Counts for the Signals, Data Health and Audit charts."""
    services = get_services(request)
    sim_now = services["runner"].clock.now
    signals = services["repos"]["signal"].list_window(end=sim_now, available_until=sim_now, limit=500_000)
    return {
        "signals": signal_overview(signals, sim_now=sim_now),
        "audit": audit_overview(services["audit"].grouped_counts()),
        # The log keeps every replay; this is the current one only, from its latest SIM_RESET.
        "audit_run": audit_overview(services["audit"].grouped_counts(min_seq=services["audit"].last_seq("SIM_RESET"))),
    }
