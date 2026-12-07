"""FastAPI application factory for RiskWeave (PLAN.md §5.3, §21)."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from riskweave import __version__
from riskweave.audit.log import InMemoryAuditStub
from riskweave.deps import AppContainer
from riskweave.errors import RiskWeaveError
from riskweave.logging import configure_logging
from riskweave.models.common import serialize_utc
from riskweave.settings import Settings, compute_config_hash, get_settings, load_rules

logger = logging.getLogger(__name__)

_FALLBACK_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>RiskWeave API</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 640px; margin: 3rem auto; padding: 0 1rem;">
  <h1>RiskWeave — Temporal Emerging-Risk Intelligence</h1>
  <p>Frontend bundle (<code>code/web/dist</code>) is not built yet. The API is online.</p>
  <ul>
    <li><a href="/health">/health</a></li>
    <li><a href="/docs">/docs (OpenAPI)</a></li>
  </ul>
</body>
</html>"""


class _HashedAssets(StaticFiles):
    """Built files carry a content hash in their name, so browsers and CDNs may keep them."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the RiskWeave FastAPI application."""
    settings = settings_override or get_settings()
    configure_logging(settings.LOG_LEVEL, secrets=settings.secret_values)
    rules, warnings = load_rules(settings.CONFIG_DIR)
    config_hash = compute_config_hash(settings.CONFIG_DIR)
    all_warnings = list(settings.startup_warnings) + warnings

    container = AppContainer(
        settings=settings,
        rules=rules,
        config_hash=config_hash,
        config_warnings=all_warnings,
        warming_up=False,
        sim_now=settings.sim_start_dt,
        audit=InMemoryAuditStub(),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.container = container
        # Fast startup (<5 s): initialize runtime services if implemented, then optionally warm-up in background
        try:
            from riskweave.runtime import initialize_container, run_warmup

            initialize_container(container)
            auto_target = settings.auto_run_to_dt
            if auto_target is not None and container.runner is not None:
                container.warming_up = True
                app.state.warmup_task = asyncio.create_task(run_warmup(container, auto_target))
        except ImportError:
            logger.info("Running with M0 stub container (runtime not yet wired)")
        yield
        task = getattr(app.state, "warmup_task", None)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if container.runner is not None and hasattr(container.runner, "pause"):
            await container.runner.pause()

    app = FastAPI(
        title="RiskWeave API",
        version=__version__,
        description="Temporal Emerging-Risk Intelligence (Decision Support Only)",
        lifespan=lifespan,
    )
    app.state.container = container

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; connect-src 'self'"
            )
        return response

    @app.exception_handler(RiskWeaveError)
    async def handle_domain_error(_request: Request, exc: RiskWeaveError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    @app.get("/health")
    async def health(request: Request) -> dict[str, Any]:
        """Liveness check; answers while the background replay is still running."""
        c: AppContainer = request.app.state.container
        sim_now = c.sim_now
        if c.runner is not None and hasattr(c.runner, "clock"):
            sim_now = c.runner.clock.now
        return {
            "status": "ok",
            "version": __version__,
            "sim_now": serialize_utc(sim_now) if sim_now is not None else None,
            "db": "ok",
            "warming_up": c.warming_up,
        }

    # Include API routers when available (populated in Step 5)
    try:
        from riskweave.api import register_routers

        register_routers(app)
    except ImportError:
        pass

    dist_dir = Path("code/web/dist")
    if not dist_dir.exists():
        dist_dir = Path(__file__).resolve().parents[2] / "web" / "dist"
    index_file = dist_dir / "index.html"
    assets_dir = dist_dir / "assets"
    if dist_dir.exists() and index_file.exists():
        if assets_dir.exists():
            app.mount("/assets", _HashedAssets(directory=str(assets_dir)), name="spa-assets")

        @app.get("/", include_in_schema=False)
        async def spa_root() -> FileResponse:
            return FileResponse(index_file)

        @app.exception_handler(StarletteHTTPException)
        async def spa_fallback(request: Request, exc: StarletteHTTPException):
            path = request.url.path
            if (
                exc.status_code == 404
                and request.method == "GET"
                and not path.startswith(("/api", "/assets", "/docs", "/redoc", "/openapi", "/health", "/_"))
            ):
                return FileResponse(index_file)
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        async def root_fallback() -> HTMLResponse:
            return HTMLResponse(_FALLBACK_HTML)

    return app


app = create_app()
