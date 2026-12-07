"""Advisory risk score and forecast (ADR-008): arithmetic, no look-ahead, and no effect on detection."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from riskweave.explain.outlook import forecast_confidence, risk_score, settings_for, track_record
from riskweave.main import create_app
from riskweave.models.common import HypothesisState
from riskweave.models.detection import HypothesisSnapshot
from riskweave.settings import Settings, load_rules

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)
FULL = {"observed": 1.0, "severity": 1.0, "processes": 1.0}


def _snap(day: int, p: float) -> HypothesisSnapshot:
    return HypothesisSnapshot(
        hypothesis_id="HYP-1",
        failure_mode_id="FM-X",
        scope_key="global",
        tick=T0 + timedelta(days=day),
        p_mid=p,
        p_opt=p,
        p_pess=p,
        ci_low=p,
        ci_high=p,
        state=HypothesisState.WATCH,
        config_hash="sha256:test",
    )


def _rising(days: int) -> list[HypothesisSnapshot]:
    return [_snap(d, 1.0 / (1.0 + math.exp(-(-2.0 + 0.4 * d)))) for d in range(days)]


def test_score_is_likelihood_times_impact_reduced_by_working_controls(repo_root: Path) -> None:
    cfg = settings_for(load_rules(repo_root / "code" / "config")[0])
    failing = risk_score(likelihood=1.0, impact_parts=FULL, control_weakness=1.0, cfg=cfg)
    working = risk_score(likelihood=1.0, impact_parts=FULL, control_weakness=0.0, cfg=cfg)
    unlikely = risk_score(likelihood=0.1, impact_parts=FULL, control_weakness=1.0, cfg=cfg)

    assert (failing["score"], failing["rating"], failing["priority"]) == (100, "CRITICAL", "P1")
    assert working["inherent_score"] == 100 and working["score"] == 60
    assert (unlikely["score"], unlikely["rating"]) == (10, "LOW")
    assert (failing["likelihood_level"], failing["impact_level"], unlikely["likelihood_level"]) == (5, 5, 1)


def test_forecast_follows_the_trend_and_never_looks_ahead() -> None:
    cfg = settings_for({})
    history = _rising(10)
    now = history[-1].tick

    rising = forecast_confidence(history, sim_now=now, cfg=cfg)
    assert rising.available and rising.direction == "rising"
    assert rising.p_expected > rising.p_now
    assert rising.p_low <= rising.p_expected <= rising.p_high
    assert 0.0 <= rising.chance_above_line <= 1.0
    assert len(rising.path) == cfg["horizon_days"]

    # snapshots after sim_now must not change the answer
    with_future = history + [_snap(30, 0.01), _snap(31, 0.01)]
    assert forecast_confidence(with_future, sim_now=now, cfg=cfg) == rising


def test_flat_history_is_steady_and_stale_history_is_not_forecast() -> None:
    cfg = settings_for({})
    flat = [_snap(d, 0.4) for d in range(8)]
    steady = forecast_confidence(flat, sim_now=flat[-1].tick, cfg=cfg)
    assert steady.direction == "steady" and abs(steady.p_expected - 0.4) < 1e-3

    stale = forecast_confidence(flat, sim_now=flat[-1].tick + timedelta(days=10), cfg=cfg)
    assert not stale.available and "Not re-scored" in stale.reason
    assert not forecast_confidence(flat[:2], sim_now=flat[1].tick, cfg=cfg).available


def test_track_record_counts_only_watched_days_and_reports_a_baseline() -> None:
    quiet = {"HYP-Q": [_snap(d, 0.01) for d in range(30)]}
    assert track_record(quiet, sim_now=T0 + timedelta(days=29), rules={})["forecasts_checked"] == 0

    active = {"HYP-1": _rising(30)}
    out = track_record(active, sim_now=T0 + timedelta(days=29), rules={})
    assert out["forecasts_checked"] > 0
    assert out["model"]["brier"] is not None and out["no_change_baseline"]["brier"] is not None


def test_outlook_endpoints_rank_risks_and_change_nothing(tmp_path: Path, repo_root: Path) -> None:
    settings = Settings(
        _env_file=None,
        DB_PATH=str(tmp_path / "outlook.db"),
        DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"),
        AUTO_RUN_TO="",
        LLM_PROVIDER="none",
    )
    with TestClient(create_app(settings_override=settings)) as client:
        assert client.post("/api/sim/run", json={"until": "2026-10-24T00:00:00Z"}).status_code == 200
        before = (client.get("/api/insights").json(), client.get("/api/hypotheses").json())

        outlook = client.get("/api/risk/outlook").json()
        scores = [i["score"] for i in outlook["items"]]
        assert outlook["enabled"] and scores == sorted(scores, reverse=True) and scores
        assert all(0 <= s <= 100 for s in scores)
        assert client.get("/api/risk/outlook").json() == outlook  # deterministic

        assert client.get("/api/risk/track-record").json()["enabled"]
        overview = client.get("/api/analytics/overview").json()
        assert overview["signals"]["total"] == client.get("/api/meta").json()["counts"]["signals"]
        assert sum(d["total"] for d in overview["signals"]["by_day"]) == overview["signals"]["total"]

        newest = client.get("/api/audit?limit=5&latest=true").json()["items"]
        oldest = client.get("/api/audit?limit=5").json()["items"]
        assert newest[0]["seq"] == overview["audit"]["total"] and oldest[0]["seq"] == 1
        assert [e["seq"] for e in newest] == sorted((e["seq"] for e in newest), reverse=True)

        assert (client.get("/api/insights").json(), client.get("/api/hypotheses").json()) == before
