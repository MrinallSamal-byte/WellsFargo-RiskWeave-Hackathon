"""API health and fallback HTML tests (PLAN.md §5.3, §21, EC-51)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from riskweave.errors import NotFoundError
from riskweave.main import create_app
from riskweave.settings import Settings


def test_health_and_fallback_root(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        DB_PATH=str(tmp_path / "test.db"),
        AUTO_RUN_TO="",
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["db"] == "ok"
        assert "version" in body
        assert "warming_up" in body
        assert resp.headers["X-Content-Type-Options"] == "nosniff"

        root = client.get("/")
        assert root.status_code == 200
        assert "RiskWeave" in root.text
        if Path("code/web/dist/index.html").exists():
            assert client.get("/assets/does_not_exist.js").status_code == 404


def test_domain_error_envelope(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, DB_PATH=str(tmp_path / "err.db"), AUTO_RUN_TO="")
    app = create_app(settings_override=settings)

    @app.get("/_test_not_found")
    def trigger_not_found() -> None:
        raise NotFoundError("Missing item", details={"id": "X"})

    with TestClient(app) as client:
        resp = client.get("/_test_not_found")
        assert resp.status_code == 404
        assert resp.json() == {
            "error": {"code": "NOT_FOUND", "message": "Missing item", "details": {"id": "X"}}
        }
