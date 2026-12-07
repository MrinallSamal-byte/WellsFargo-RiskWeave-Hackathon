"""API and as_of isolation tests for operator helper endpoints (RW-08, RW-12, RW-15)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from riskweave.main import create_app
from riskweave.settings import Settings


def test_helper_endpoints_and_asof_isolation(tmp_path: Path, repo_root: Path) -> None:
    settings = Settings(
        DB_PATH=str(tmp_path / "helpers.db"),
        DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"),
        LLM_PROVIDER="none",
        AUTO_RUN_TO="",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # Advance simulation through early November so multi-story emergence exists
        step_resp = client.post("/api/sim/run", json={"until": "2026-11-06T00:00:00Z"})
        assert step_resp.status_code == 200

        # 1. Portfolio Exposure Matrix
        port = client.get("/api/portfolio").json()
        assert len(port["themes"]) >= 4
        assert len(port["orgs"]) >= 3
        assert len(port["cells"]) == len(port["themes"]) * len(port["orgs"])
        assert port["total_active_entries"] > 0

        # Historical as_of isolation on Portfolio Matrix
        port_early = client.get("/api/portfolio?as_of=2026-09-02T00:00:00Z").json()
        assert port_early["total_active_entries"] <= port["total_active_entries"]
        for cell in port_early["cells"]:
            if cell["top_item"]:
                assert cell["count"] >= 1

        # 2. Manual Intake duplicate & signal overlap check
        intake = client.post(
            "/api/intake/similar",
            json={
                "title": "Mobile app checkout failures and OTP timeouts",
                "description": "Customers seeing elevated latency and token failures across mobile gateway",
                "entity_ids": ["APP-MOB", "APP-IAM"],
                "limit": 5,
            },
        )
        assert intake.status_code == 200
        intake_data = intake.json()
        assert isinstance(intake_data["similar_insights"], list)
        assert isinstance(intake_data["matching_signals"], list)
        assert len(intake_data["suggested_fms"]) >= 1

        # Historical as_of must not return insights or signals from after that cutoff
        intake_day1 = client.post(
            "/api/intake/similar",
            json={
                "title": "Mobile app checkout failures",
                "entity_ids": ["APP-MOB"],
                "as_of": "2026-09-01T00:00:00Z",
            },
        ).json()
        for sig in intake_day1["matching_signals"]:
            assert sig["event_time"] <= "2026-09-01T23:59:59+00:00"

        # 3. Similar insights + 4. What-If non-mutating simulator
        insights = client.get("/api/insights").json()["items"]
        assert len(insights) > 0
        target = insights[0]
        iid = target["insight_id"]
        orig_detail = client.get(f"/api/insights/{iid}").json()

        sim_resp = client.get(f"/api/insights/{iid}/similar?limit=4")
        assert sim_resp.status_code == 200
        for row in sim_resp.json()["items"]:
            assert row["insight_id"] != iid
            assert 0.0 < row["similarity"] <= 1.0
            assert row["reason"]

        # Baseline what-if (no exclusions)
        wf_base = client.post(f"/api/insights/{iid}/whatif", json={})
        assert wf_base.status_code == 200
        wf_base_data = wf_base.json()
        assert wf_base_data["simulated"]["excluded_count"] == 0

        # Excluding the heaviest evidence signal lowers confidence
        top_ev = max(orig_detail["evidence"], key=lambda e: e["weight"])
        wf_drop = client.post(
            f"/api/insights/{iid}/whatif",
            json={"exclude_signal_ids": [top_ev["signal_id"]]},
        )
        assert wf_drop.status_code == 200
        wf_drop_data = wf_drop.json()
        assert wf_drop_data["simulated"]["excluded_count"] == 1
        assert wf_drop_data["simulated"]["p_mid"] <= wf_drop_data["baseline"]["p_mid"]

        # Adding simulated effective control counter-evidence decreases p_mid
        wf_ctrl = client.post(
            f"/api/insights/{iid}/whatif",
            json={"extra_counter_weight": 1.0},
        )
        assert wf_ctrl.status_code == 200
        assert wf_ctrl.json()["simulated"]["p_mid"] < wf_ctrl.json()["baseline"]["p_mid"]

        # Verify persisted insight remained completely untouched by what-if checks
        after_detail = client.get(f"/api/insights/{iid}").json()
        assert after_detail["confidence"]["p_mid"] == orig_detail["confidence"]["p_mid"]
        assert after_detail["state"] == orig_detail["state"]

        # Negative cases
        assert client.get("/api/insights/INS-doesnotexist/similar").status_code == 404
        assert client.post("/api/insights/INS-doesnotexist/whatif", json={}).status_code == 404
        assert client.get("/api/insights/bad;id/similar").status_code == 422
