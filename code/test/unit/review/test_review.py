"""Unit tests for reviewer workflow permissions, optimistic lock, challenge rescore, and dismiss mute (T-REV-01..04)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from riskweave.errors import ConflictError, ForbiddenError
from riskweave.models.common import ActorRole, HypothesisState, ReviewActionType, ReviewStatus, SourceType
from riskweave.models.records import Signal
from riskweave.models.review import ReviewActionRequest
from riskweave.runtime import build_runtime_services
from riskweave.settings import Settings


def _seed_emerging_insight(tmp_path: Path, repo_root: Path):
    settings = Settings(
        _env_file=None,
        DB_PATH=str(tmp_path / "rev.db"),
        DATASET_DIR=str(repo_root / "code" / "data" / "synthetic"),
        CONFIG_DIR=str(repo_root / "code" / "config"),
        AUTO_RUN_TO="",
    )
    services = build_runtime_services(settings=settings, do_reset=True)
    runner = services["runner"]
    # Step to D39 so SCN-1 insight exists
    runner.run_until(datetime(2026, 10, 24, 0, 0, tzinfo=timezone.utc))  # version A: SCN-1 emerges 2026-10-18
    ins_repo = services["repos"]["insight"]
    insights = ins_repo.list_all()
    assert insights, "Expected at least one insight by D54"
    target = max(insights, key=lambda i: i.confidence.p_mid)
    return services, target


def test_T_REV_01_02_03_04_workflow_permissions_lock_challenge_dismiss(tmp_path: Path, repo_root: Path) -> None:
    services, ins = _seed_emerging_insight(tmp_path, repo_root)
    rev = services["review"]
    sim_now = services["runner"].clock.now

    # T-REV-01: Analyst cannot CONFIRM (403 ForbiddenError)
    with pytest.raises(ForbiddenError):
        rev.apply(
            ins.insight_id,
            ReviewActionRequest(action=ReviewActionType.CONFIRM, reason_text="Confirm", expected_version=ins.version),
            actor="analyst.alex",
            role=ActorRole.ANALYST,
            sim_now=sim_now,
        )

    # T-REV-03: Stale version raises 409 ConflictError
    with pytest.raises(ConflictError):
        rev.apply(
            ins.insight_id,
            ReviewActionRequest(action=ReviewActionType.ACKNOWLEDGE, expected_version=999),
            actor="analyst.alex",
            role=ActorRole.ANALYST,
            sim_now=sim_now,
        )

    # Acknowledge succeeds and increments version
    acked = rev.apply(
        ins.insight_id,
        ReviewActionRequest(action=ReviewActionType.ACKNOWLEDGE, expected_version=ins.version),
        actor="analyst.alex",
        role=ActorRole.ANALYST,
        sim_now=sim_now,
    )
    assert acked.review_status == ReviewStatus.ACKNOWLEDGED
    assert acked.version == ins.version + 1

    # T-REV-02: CHALLENGE_EVIDENCE disputes link and rescores immediately
    top_ev = max(acked.evidence, key=lambda e: e.weight)
    challenged = rev.apply(
        acked.insight_id,
        ReviewActionRequest(
            action=ReviewActionType.CHALLENGE_EVIDENCE,
            evidence_id=top_ev.signal_id,
            reason_text="False correlation during maintenance window",
            expected_version=acked.version,
        ),
        actor="analyst.alex",
        role=ActorRole.ANALYST,
        sim_now=sim_now,
    )
    assert challenged.confidence.p_mid <= acked.confidence.p_mid
    ch_ev = next(e for e in challenged.evidence if e.signal_id == top_ev.signal_id)
    assert ch_ev.disputed is True

    # T-REV-04: DISMISS mutes hypothesis
    dismissed = rev.apply(
        challenged.insight_id,
        ReviewActionRequest(
            action=ReviewActionType.DISMISS,
            reason_code="NOT_A_RISK",
            reason_text="Reviewed and accepted",
            expected_version=challenged.version,
        ),
        actor="analyst.alex",
        role=ActorRole.ANALYST,
        sim_now=sim_now,
    )
    assert dismissed.review_status == ReviewStatus.DISMISSED

    # A closed risk cannot be quietly moved back; a reviewer has to reopen it first
    with pytest.raises(ConflictError):
        rev.apply(
            dismissed.insight_id,
            ReviewActionRequest(action=ReviewActionType.ACKNOWLEDGE, expected_version=dismissed.version),
            actor="analyst.alex",
            role=ActorRole.ANALYST,
            sim_now=sim_now,
        )
    assert services["detection"]._runtime[dismissed.hypothesis_id].dismissed is True
