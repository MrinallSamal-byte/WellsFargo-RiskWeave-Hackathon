"""API router registration (PLAN.md §21)."""

from __future__ import annotations

from fastapi import FastAPI

from riskweave.api.routers_analytics import router as analytics_router
from riskweave.api.routers_core import router as core_router
from riskweave.api.routers_graph_signals import router as graph_signals_router
from riskweave.api.routers_helpers import router as helpers_router
from riskweave.api.routers_insights_eval import router as insights_eval_router


def register_routers(app: FastAPI) -> None:
    app.include_router(core_router)
    app.include_router(graph_signals_router)
    app.include_router(insights_eval_router)
    app.include_router(analytics_router)
    app.include_router(helpers_router)
