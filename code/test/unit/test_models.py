"""Contract unit tests for riskweave.models (PLAN.md §8, §15.1, §26.2)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from riskweave.models import (
    AffectedEntity,
    ConfidenceSummary,
    Entity,
    EntityType,
    EvidenceItemLink,
    FailureModeRef,
    FeatureContribution,
    HypothesisSnapshot,
    HypothesisState,
    Insight,
    InsightEvidenceItem,
    InsightKind,
    InsightTiming,
    NarrativePayload,
    RawRecord,
    ReviewStatus,
    RiskThemeRef,
    Signal,
    SourceType,
)


def test_signal_roundtrip_and_utc_normalization() -> None:
    naive = datetime(2026, 10, 5, 14, 30, 0)
    sig = Signal(
        signal_id="SIG-abc1234567",
        source_type=SourceType.INCIDENT,
        source_record_id="INC-0001",
        version=1,
        title="Elevated timeouts",
        severity=0.75,
        event_time=naive,
        available_at="2026-10-05T15:00:00Z",
        entity_refs={"application": ["APP-PGW"]},
    )
    assert sig.event_time.tzinfo == timezone.utc
    assert sig.available_at.tzinfo == timezone.utc
    dumped = sig.model_dump_json()
    assert '"2026-10-05T14:30:00Z"' in dumped
    restored = Signal.model_validate_json(dumped)
    assert restored == sig


def test_models_forbid_extra_fields() -> None:
    with pytest.raises(ValidationError):
        Entity(
            entity_id="APP-1",
            entity_type=EntityType.APPLICATION,
            name="App",
            unexpected_field="boom",  # type: ignore[call-arg]
        )


def test_raw_record_and_hypothesis_snapshot_contracts() -> None:
    raw = RawRecord(
        raw_id="raw-1",
        source_type=SourceType.ISSUE,
        source_system="grc",
        source_record_id="ISS-1",
        payload={"title": "Test"},
        event_time="2026-09-22T09:10:00Z",
        available_at="2026-09-22T10:00:00Z",
        ingested_tick="2026-09-23T00:00:00Z",
        checksum="deadbeef",
        status="ACCEPTED",
    )
    assert raw.source_type == "ISSUE"

    snap = HypothesisSnapshot(
        hypothesis_id="HYP-FM-ATO-1234",
        failure_mode_id="FM-ATO",
        scope_key="APP-MOB",
        scope_entities=["APP-MOB"],
        tick="2026-10-05T00:00:00Z",
        features={"f_acc": 0.8},
        contributions=[FeatureContribution(feature="f_acc", value=0.8, beta=2.0, contribution=1.6)],
        gates={"G1": True, "G2": True, "G3": True, "G4": True, "G5": True, "G6": True},
        p_mid=0.83,
        p_opt=0.88,
        p_pess=0.76,
        ci_low=0.66,
        ci_high=0.92,
        state=HypothesisState.EMERGING,
        evidence_ids=["SIG-1"],
        config_hash="sha256:test",
    )
    assert snap.state == HypothesisState.EMERGING


def test_insight_contract_complete_roundtrip() -> None:
    insight = Insight(
        insight_id="INS-7f3a2c",
        version=1,
        hypothesis_id="HYP-FM-ATO-1c9e",
        kind=InsightKind.KNOWN_FAILURE_MODE,
        state=HypothesisState.EMERGING,
        review_status=ReviewStatus.UNREVIEWED,
        title="Emerging risk example",
        failure_mode=FailureModeRef(
            id="FM-ATO",
            name="Account takeover",
            risk_theme=RiskThemeRef(id="RT-EXTFRAUD", name="External fraud"),
        ),
        affected_entities=[AffectedEntity(id="APP-MOB", type="Application", role="origin", weight=0.5)],
        confidence=ConfidenceSummary(
            p_mid=0.83, p_opt=0.88, p_pess=0.76, interval_80=[0.66, 0.92], label="High"
        ),
        timing=InsightTiming(
            first_signal_at="2026-09-22T09:10:00Z",
            watch_since="2026-09-27T00:00:00Z",
            became_significant_at="2026-10-05T00:00:00Z",
            as_of="2026-10-05T00:00:00Z",
        ),
        evidence=[
            InsightEvidenceItem(
                signal_id="SIG-1",
                source_type=SourceType.CONTROL_TEST,
                source_record_id="CT-1",
                title="Partial failure",
                event_time="2026-09-27T12:00:00Z",
                available_at="2026-09-27T14:00:00Z",
                weight=0.4,
                share=0.2,
                link=EvidenceItemLink(confidence=0.8, explicit=1.0),
            )
        ],
        narrative=NarrativePayload(text="Summary [SIG-1].", source="template", validated=True),
        config_hash="sha256:abc",
    )
    restored = Insight.model_validate_json(insight.model_dump_json(by_alias=True))
    assert restored.insight_id == "INS-7f3a2c"
    assert restored.exposure is None
