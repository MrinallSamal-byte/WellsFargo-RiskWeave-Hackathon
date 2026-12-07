"""API integration tests covering endpoints, auth, errors, and review flow (T-API-*)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from riskweave.main import create_app
from riskweave.settings import Settings


def test_T_API_full_flow_and_error_paths(tmp_path: Path, repo_root: Path) -> None:
    settings = Settings(
        _env_file=None,
        DB_PATH=str(tmp_path / "api.db"),
        DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"),
        AUTO_RUN_TO="",
        LLM_PROVIDER="none",
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/meta").status_code == 200
        assert client.get("/api/config").status_code == 200
        assert client.get("/api/sim/state").status_code == 200

        # Non-admin reset forbidden (403)
        r_forbid = client.post("/api/sim/reset", json={"seed": 42}, headers={"X-Role": "analyst"})
        assert r_forbid.status_code == 403

        # Step through D39 (38 ticks from D1) to trigger SCN-1 emergence
        r_run = client.post("/api/sim/run", json={"until": "2026-10-24T00:00:00Z"})  # version A: SCN-1 emerges 2026-10-18
        assert r_run.status_code == 200

        # List insights & inspect detail endpoints
        ins_list = client.get("/api/insights").json()["items"]
        assert len(ins_list) >= 1
        top_ins = max(ins_list, key=lambda x: x["confidence"]["p_mid"])
        iid = top_ins["insight_id"]

        assert client.get(f"/api/insights/{iid}").status_code == 200
        assert client.get(f"/api/insights/{iid}/versions").status_code == 200
        assert client.get(f"/api/insights/{iid}/timeline").status_code == 200
        gr_ins = client.get(f"/api/insights/{iid}/graph")
        assert gr_ins.status_code == 200 and "data" in gr_ins.json()["nodes"][0]
        assert client.get(f"/api/insights/{iid}/sensitivity").status_code == 200
        assert client.post(f"/api/insights/{iid}/narrative/regenerate").status_code == 202

        # Graph, signals, timeseries, entities, audit endpoints
        gr_all = client.get("/api/graph?focus=FM-ATO")
        assert gr_all.status_code == 200 and len(gr_all.json()["nodes"]) > 0 and "data" in gr_all.json()["nodes"][0]
        assert client.get("/api/graph/stats").status_code == 200
        assert client.get("/api/graph/export?format=cypher").status_code == 200
        assert client.get("/api/signals?limit=10").status_code == 200
        ts_series = client.get("/api/timeseries/series")
        assert ts_series.status_code == 200 and any(
            s["entity_id"] == "APP-MOB" and s["metric_id"] == "device_fp_null_rate_pct"
            for s in ts_series.json()["items"]
        )
        ts_r = client.get("/api/timeseries?metric=latency_p95_ms&entity=APP-MOB")
        assert ts_r.status_code == 200 and len(ts_r.json()["points"]) > 0
        assert client.get("/api/entities/APP-MOB").status_code == 200
        prof_r = client.get("/api/entities/APP-MOB/profile")
        assert prof_r.status_code == 200
        prof = prof_r.json()
        assert prof["entity"]["entity_id"] == "APP-MOB"
        assert prof["signal_total"] >= 1
        assert len(prof["telemetry_series"]) >= 1
        # Earlier as_of hides insights created later
        prof_early = client.get("/api/entities/APP-MOB/profile?as_of=2026-09-10T00:00:00Z")
        assert prof_early.status_code == 200 and len(prof_early.json()["insights"]) == 0
        assert client.get("/api/entities/APP-DOESNOTEXIST/profile").status_code == 404
        imp_r = client.get("/api/entities/VND-SMS/impact")
        assert imp_r.status_code == 200 and imp_r.json()["found"] is True
        assert client.get("/api/controls/assurance").status_code == 200
        assert client.get("/api/controls/health").status_code == 200
        assert client.get("/api/data-health").status_code == 200
        exp_html = client.get(f"/api/insights/{iid}/export?format=html")
        assert exp_html.status_code == 200 and "Decision support only" in exp_html.text
        exp_zip = client.get(f"/api/insights/{iid}/export?format=zip")
        assert exp_zip.status_code == 200 and exp_zip.headers["content-type"] == "application/zip"
        assert client.get(f"/api/insights/{iid}/export?format=json").status_code == 200
        assert client.get("/api/hypotheses").status_code == 200

        # Audit verify passes (and EXPORT events logged)
        ver = client.get("/api/audit/verify").json()
        assert ver["valid"] is True and ver["checked"] > 0
        export_audits = client.get(f"/api/audit?object_id={iid}&event_type=EXPORT").json()["items"]
        assert len(export_audits) >= 3

        # Error paths
        assert client.get("/api/insights/INS-doesnotexist").status_code == 404
        assert client.get("/api/entities/bad;id").status_code == 422
