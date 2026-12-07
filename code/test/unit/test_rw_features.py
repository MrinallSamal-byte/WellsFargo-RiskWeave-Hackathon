"""Unit tests for P1 Real-World features RW-01..RW-05 (PLAN.md §36.1)."""

from __future__ import annotations

import hashlib
import io
import math
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import networkx as nx
import pytest

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.detection.control_advisor import compute_controls_assurance, recommend_controls_for_insight
from riskweave.detection.features import compute_features
from riskweave.detection.forecast import forecast_trajectory
from riskweave.detection.scoring import score
from riskweave.detection.uncertainty import compute_uncertainty
from riskweave.explain.export import export_insight_html, export_insight_zip
from riskweave.graph.impact import compute_blast_radius
from riskweave.graph.store import GraphStore
from riskweave.models.common import EntityType, HypothesisState, InsightKind, ReviewStatus, SourceType
from riskweave.models.detection import HypothesisSnapshot
from riskweave.models.insight import (
    AffectedEntity,
    ConfidenceSummary,
    EvidenceItemLink,
    FailureModeRef,
    GraphPathSummary,
    Insight,
    InsightEvidenceItem,
    InsightTiming,
    NarrativePayload,
    TemporalPatternItem,
    TimelinePayload,
    TimelineScorePoint,
)
from riskweave.models.records import Entity, RawRecord, Signal, TimeseriesPoint
from riskweave.models.temporal import DataGap
from riskweave.settings import load_rules
from riskweave.temporal.data_health import compute_data_health

T0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)


def _sig(
    sid: str,
    stype: SourceType = SourceType.ISSUE,
    *,
    title: str = "Signal",
    ev_dt: datetime = T0,
    avail_dt: datetime | None = None,
    sev: float = 0.7,
    status: str | None = None,
    refs: dict[str, list[str]] | None = None,
    flags: list[str] | None = None,
) -> Signal:
    return Signal(
        signal_id=sid,
        source_type=stype,
        source_record_id=sid,
        title=title,
        severity=sev,
        status=status,
        event_time=ev_dt,
        available_at=avail_dt or ev_dt,
        entity_refs=refs or {},
        flags=flags or [],
    )


def _make_insight(*, evidence: list[InsightEvidenceItem] | None = None, title: str = "Emerging risk test") -> Insight:
    evs = evidence or [
        InsightEvidenceItem(
            signal_id="SIG-1",
            source_type=SourceType.ISSUE,
            source_record_id="ISS-1",
            title="Primary issue evidence",
            event_time=T0,
            available_at=T0,
            weight=0.8,
            share=1.0,
            link=EvidenceItemLink(confidence=0.9, explicit=0.9),
        )
    ]
    return Insight(
        insight_id="INS-testrw01",
        version=1,
        hypothesis_id="HYP-testrw01",
        kind=InsightKind.KNOWN_FAILURE_MODE,
        state=HypothesisState.EMERGING,
        review_status=ReviewStatus.UNREVIEWED,
        title=title,
        failure_mode=FailureModeRef(id="FM-ATO", name="Account Takeover"),
        affected_entities=[AffectedEntity(id="APP-1", type="Application", name="Mobile", role="affected", weight=1.0)],
        confidence=ConfidenceSummary(
            p_mid=0.78, p_opt=0.84, p_pess=0.71, interval_80=[0.66, 0.87], label="High"
        ),
        timing=InsightTiming(first_signal_at=T0, watch_since=T0, became_significant_at=T0 + timedelta(days=5), as_of=T0 + timedelta(days=7)),
        temporal_patterns=[TemporalPatternItem(type="ACCELERATION", text="Rate increased 2.0x")],
        evidence=evs,
        open_questions=["Check step-up OTP configuration?"],
        graph_paths=[GraphPathSummary(**{"from": "SIG-1", "to": "FM-ATO", "nodes": ["SIG-1", "APP-1", "FM-ATO"], "score": 0.9})],
        narrative=NarrativePayload(text="Deterministic narrative on ISS-1.", source="template", validated=True),
        exposure={
            "score": 0.9,
            "critical_processes": [{"id": "PRC-1", "name": "Retail Login", "score": 0.9}],
            "impacted_apps": [{"id": "APP-1", "name": "Mobile", "score": 0.9}],
            "owners": [],
            "controls_at_risk": [],
        },
        control_recommendations=[{"priority": "HIGH", "reason": "Ad-hoc test recommended"}],
        config_hash="sha256:test",
    )


def test_T_RW_01a_blast_radius_toy_graph() -> None:
    """T-RW-01a: Exact impact list, tiers, owners, processes, and controls on toy graph."""
    g = nx.MultiDiGraph()
    g.add_node("V1", node_type="Vendor", label="SMS Provider", props={})
    g.add_node("A1", node_type="Application", label="Auth App", props={"criticality": 1})
    g.add_node("A2", node_type="Application", label="Portal", props={"criticality": 2})
    g.add_node("P1", node_type="BusinessProcess", label="Customer Login", props={"criticality": 1})
    g.add_node("OU1", node_type="OrgUnit", label="Identity Ops", props={})
    g.add_node("C1", node_type="Control", label="Failover Check", props={})

    g.add_edge("A1", "V1", rel="DEPENDS_ON", confidence=0.9)
    g.add_edge("A2", "A1", rel="DEPENDS_ON", confidence=0.8)
    g.add_edge("A1", "P1", rel="SUPPORTS", confidence=1.0)
    g.add_edge("OU1", "P1", rel="OWNS", confidence=1.0)
    g.add_edge("C1", "A1", rel="OPERATES_ON", confidence=1.0)

    res = compute_blast_radius(g, "V1")
    assert res["found"] is True
    assert [a["id"] for a in res["impacted_apps"]] == ["A1", "A2"]
    assert res["impacted_apps"][0]["tier"] == "direct"
    assert res["impacted_apps"][0]["score"] == pytest.approx(0.9, abs=1e-4)
    # Indirect: 0.9 * 0.8 * crit2(0.7) = 0.504
    assert res["impacted_apps"][1]["tier"] == "indirect"
    assert res["impacted_apps"][1]["score"] == pytest.approx(0.504, abs=1e-4)
    assert [p["id"] for p in res["critical_processes"]] == ["P1"]
    assert [o["id"] for o in res["owners"]] == ["OU1"]
    assert [c["id"] for c in res["controls_at_risk"]] == ["C1"]


def test_T_RW_01b_blast_radius_cycle_and_disconnected() -> None:
    """T-RW-01b: Cycles terminate cleanly, depth cap applies, disconnected node returns note."""
    g = nx.MultiDiGraph()
    g.add_node("X", node_type="Application", label="X", props={"criticality": 1})
    g.add_node("Y", node_type="Application", label="Y", props={"criticality": 1})
    g.add_node("SOLO", node_type="Application", label="Solo", props={"criticality": 3})
    g.add_edge("Y", "X", rel="DEPENDS_ON", confidence=1.0)
    g.add_edge("X", "Y", rel="DEPENDS_ON", confidence=1.0)

    cyc = compute_blast_radius(g, "X", depth=4)
    assert cyc["found"] is True
    assert [a["id"] for a in cyc["impacted_apps"]] == ["Y"]

    iso = compute_blast_radius(g, "SOLO")
    assert iso["found"] is True
    assert iso["ranked"] == []
    assert "no downstream dependencies known" in iso["note"].lower()


def _snap(day: int, p_mid: float, state: HypothesisState = HypothesisState.WATCH) -> HypothesisSnapshot:
    return HypothesisSnapshot(
        hypothesis_id="HYP-1",
        failure_mode_id="FM-ATO",
        scope_key="global",
        tick=T0 + timedelta(days=day),
        p_mid=p_mid,
        p_opt=min(1.0, p_mid + 0.05),
        p_pess=max(0.0, p_mid - 0.05),
        ci_low=max(0.0, p_mid - 0.08),
        ci_high=min(1.0, p_mid + 0.08),
        state=state,
        config_hash="sha256:test",
    )


def test_T_RW_02a_forecast_linear_logit(repo_root: Path) -> None:
    """T-RW-02a: Known exact linear logit progression gives exact expected ETA days."""
    rules, _ = load_rules(repo_root / "code" / "config")
    # Build y(t) = -0.5 + 0.25 * t; threshold logit(0.70) = ln(0.7/0.3) ~= 0.8473
    # At t=4: y=0.5, gap ~= 0.3473, slope=0.25 -> ETA ~= 1.39 days -> range [1, 2]
    snaps = []
    for d in range(5):
        y = -0.5 + 0.25 * d
        p = 1.0 / (1.0 + math.exp(-y))
        snaps.append(_snap(d, p, HypothesisState.WATCH))

    res = forecast_trajectory(snaps, rules)
    assert res is not None
    assert res["method"] == "theil-sen on logit"
    assert res["slope_per_day"] == pytest.approx(0.25, abs=0.01)
    assert res["eta_days"] is not None
    lo, hi = res["eta_days"]
    assert 1 <= lo <= hi <= 3


def test_T_RW_02b_c_forecast_noisy_and_state_invariant(repo_root: Path) -> None:
    """T-RW-02b/c: Noisy flat data gives no ETA; forecast never mutates snapshot state."""
    rules, _ = load_rules(repo_root / "code" / "config")
    snaps = [
        _snap(0, 0.40, HypothesisState.WATCH),
        _snap(1, 0.28, HypothesisState.WATCH),
        _snap(2, 0.41, HypothesisState.WATCH),
        _snap(3, 0.27, HypothesisState.WATCH),
        _snap(4, 0.39, HypothesisState.WATCH),
    ]
    before_states = [s.state for s in snaps]
    res = forecast_trajectory(snaps, rules)
    assert res is not None
    assert res["eta_days"] is None
    assert [s.state for s in snaps] == before_states


def test_T_RW_03a_control_advisor_and_assurance(tmp_path: Path, repo_root: Path) -> None:
    """T-RW-03a: STALE_TEST, OVERDUE, PARTIAL_RESULT, IMPLICATED_BY_EVIDENCE & coverage gaps."""
    rules, _ = load_rules(repo_root / "code" / "config")
    eng = get_engine(tmp_path / "rw3.db")
    create_all(eng)
    ref_repo = ReferenceRepo(eng)
    sig_repo = SignalRepo(eng)

    ents = [
        Entity(entity_id="FM-1", entity_type=EntityType.FAILURE_MODE, name="Test FM 1"),
        Entity(entity_id="FM-GAP", entity_type=EntityType.FAILURE_MODE, name="Gap FM"),
        Entity(entity_id="APP-1", entity_type=EntityType.APPLICATION, name="App One"),
        Entity(entity_id="CTL-STALE", entity_type=EntityType.CONTROL, name="Stale Control", attributes={"mitigates": ["FM-1"], "operates_on": ["APP-1"], "control_type": "detective", "frequency_days": 30, "owner_ou": "OU-1"}),
        Entity(entity_id="CTL-PARTIAL", entity_type=EntityType.CONTROL, name="Partial Control", attributes={"mitigates": ["FM-1"], "operates_on": ["APP-1"], "control_type": "preventive", "frequency_days": 7, "owner_ou": "OU-1"}),
        Entity(entity_id="CTL-EX3", entity_type=EntityType.CONTROL, name="Third Control", attributes={"mitigates": ["FM-1"], "operates_on": ["APP-1"], "control_type": "detective", "frequency_days": 30, "owner_ou": "OU-1"}),
    ]
    ref_repo.replace_all(ents)
    gs = GraphStore(eng, SQLiteAuditLog(eng))
    gs.g.add_node("FM-1", node_type="FailureMode", label="Test FM 1", props={})
    gs.g.add_node("APP-1", node_type="Application", label="App One", props={})
    gs.g.add_node("CTL-STALE", node_type="Control", label="Stale Control", props={"frequency_days": 30})
    gs.g.add_node("CTL-PARTIAL", node_type="Control", label="Partial Control", props={"frequency_days": 7})
    gs.g.add_edge("CTL-STALE", "FM-1", rel="MITIGATES", confidence=0.9)
    gs.g.add_edge("CTL-STALE", "APP-1", rel="OPERATES_ON", confidence=0.9)
    gs.g.add_edge("CTL-PARTIAL", "FM-1", rel="MITIGATES", confidence=0.9)
    gs.g.add_edge("CTL-PARTIAL", "APP-1", rel="OPERATES_ON", confidence=0.9)

    now = T0 + timedelta(days=40)
    # CTL-STALE last tested at T0 - 5 days (before first_signal T0) -> STALE_TEST + implicated
    sig_repo.upsert(_sig("SIG-T1", SourceType.CONTROL_TEST, title="CTL-STALE effective", ev_dt=T0 - timedelta(days=5), status="Effective", refs={"control": ["CTL-STALE"]}))
    # CTL-PARTIAL partially effective and overdue (> 14 days ago)
    sig_repo.upsert(_sig("SIG-T2", SourceType.CONTROL_TEST, title="CTL-PARTIAL test", ev_dt=T0 + timedelta(days=10), status="Partially Effective", refs={"control": ["CTL-PARTIAL"]}))
    # Evidence mentioning CTL-STALE
    iss = _sig("SIG-ISS", SourceType.ISSUE, title="Exception found in CTL-STALE", ev_dt=T0 + timedelta(days=5), refs={"application": ["APP-1"], "control": ["CTL-STALE"]})
    sig_repo.upsert(iss)
    gs.g.add_node("SIG-ISS", node_type="Signal", label="Exception", props={})
    gs.g.add_edge("SIG-ISS", "CTL-STALE", rel="MENTIONS", confidence=0.8)

    ins = _make_insight(
        evidence=[
            InsightEvidenceItem(
                signal_id="SIG-ISS",
                source_type=SourceType.ISSUE,
                source_record_id="ISS-CTL",
                title="Exception found in CTL-STALE",
                event_time=T0 + timedelta(days=5),
                available_at=T0 + timedelta(days=5),
                weight=0.9,
                share=1.0,
                link=EvidenceItemLink(confidence=0.9, explicit=0.9, path=["SIG-ISS", "CTL-STALE"]),
            )
        ]
    )
    ins.failure_mode = FailureModeRef(id="FM-1", name="Test FM 1")
    ins.affected_entities = [AffectedEntity(id="APP-1", type="Application", name="App One", role="affected", weight=1.0)]

    recs = recommend_controls_for_insight(ins, gs, sig_repo, sim_now=now, rules=rules)
    rec_map = {r["control_id"]: set(r["reasons"]) for r in recs}
    assert "STALE_TEST" in rec_map["CTL-STALE"]
    assert "IMPLICATED_BY_EVIDENCE" in rec_map["CTL-STALE"]
    assert "PARTIAL_RESULT" in rec_map["CTL-PARTIAL"]
    assert "OVERDUE" in rec_map["CTL-PARTIAL"]

    assur = compute_controls_assurance(gs, ref_repo, sig_repo, sim_now=now, rules=rules)
    assert any(g["failure_mode_id"] == "FM-GAP" and g["gap"] == "NO_CONTROL" for g in assur["failure_mode_gaps"])
    ctrl_flags = {c["control_id"]: set(c["flags"]) for c in assur["controls"]}
    assert "OWNER_CONCENTRATION" in ctrl_flags["CTL-STALE"]
    assert "OVERDUE" in ctrl_flags["CTL-PARTIAL"]


def test_T_RW_04a_b_c_export_html_zip_and_xss() -> None:
    """T-RW-04a/b/c: Complete HTML without <script>, verified ZIP MANIFEST.sha256, XSS escaping."""
    xss_ev = InsightEvidenceItem(
        signal_id="SIG-XSS",
        source_type=SourceType.COMPLAINT,
        source_record_id="CMP-XSS",
        title='<img src=x onerror=alert(1)> Customer issue <script>evil()</script>',
        event_time=T0,
        available_at=T0,
        weight=0.7,
        share=1.0,
        link=EvidenceItemLink(confidence=0.8, semantic=0.8),
    )
    ins = _make_insight(evidence=[xss_ev], title='Risk <script>alert(1)</script>')
    tl = TimelinePayload(
        insight_id=ins.insight_id,
        thresholds={"emerge": 0.70, "watch": 0.35},
        score_curve=[
            TimelineScorePoint(tick=T0, p_mid=0.4, p_opt=0.45, p_pess=0.35, ci_low=0.3, ci_high=0.5, state=HypothesisState.WATCH),
            TimelineScorePoint(tick=T0 + timedelta(days=5), p_mid=0.78, p_opt=0.84, p_pess=0.71, ci_low=0.66, ci_high=0.87, state=HypothesisState.EMERGING),
        ],
    )
    actions = [{"sim_time": "2026-09-08T00:00:00Z", "action": "ACKNOWLEDGE", "actor": "analyst1", "reason_text": "Reviewed"}]
    audits = [{"seq": 1, "event_type": "INSIGHT_VERSION_CREATED", "hash": "abcdef1234567890abcdef1234567890"}]

    # T-RW-04a & T-RW-04c
    html_doc = export_insight_html(ins, actions=actions, audit_events=audits, timeline=tl)
    for required in [
        "Decision support only",
        "Narrative",
        "Score Evolution",
        "Temporal Patterns",
        "Evidence",
        "Knowledge Graph Paths",
        "Counter-Evidence",
        "Uncertainty",
        "Exposure (Blast Radius)",
        "Control Recommendations",
        "Reviewer Actions",
        "Audit Excerpt",
        "<svg",
        "<polyline",
    ]:
        assert required in html_doc
    assert "<script" not in html_doc.lower()
    assert "<img" not in html_doc.lower()
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_doc

    # T-RW-04b
    zbytes = export_insight_zip(
        ins,
        raw_records=[{"source_record_id": "CMP-XSS", "payload": {"k": "v"}}],
        actions=actions,
        audit_events=audits,
        graph_payload={"nodes": [{"data": {"id": "SIG-XSS"}}], "edges": []},
        timeline=tl,
    )
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        names = set(zf.namelist())
        expected_files = {"insight.json", "evidence.csv", "raw_records.jsonl", "audit.jsonl", "graph.json", "report.html", "MANIFEST.sha256"}
        assert expected_files.issubset(names)
        manifest = zf.read("MANIFEST.sha256").decode("utf-8").strip().splitlines()
        assert len(manifest) == 6
        for line in manifest:
            digest, fname = line.split("  ", 1)
            actual = hashlib.sha256(zf.read(fname)).hexdigest()
            assert digest == actual


def test_T_RW_05a_b_c_data_health_and_gap_propagation(tmp_path: Path, repo_root: Path) -> None:
    """T-RW-05a/b/c: Silent feed detection, late backlog DEGRADED flag, DATA_GAP uncertainty spread."""
    rules, _ = load_rules(repo_root / "code" / "config")
    eng = get_engine(tmp_path / "rw5.db")
    create_all(eng)
    raw_repo = RawRepo(eng)
    sig_repo = SignalRepo(eng)
    ts_repo = TimeseriesRepo(eng)

    # Regular 12h SIEM feed then silent for 72h -> SILENT
    for h in (0, 12, 24, 36):
        dt = T0 + timedelta(hours=h)
        sig_repo.upsert(
            _sig(f"S-{h}", SourceType.SECURITY_ALERT, title="Alert", ev_dt=dt, avail_dt=dt, flags=["src_sys:siem"])
        )
    # Steady healthy daily feed aligned before midnight/tick boundary -> HEALTHY
    for d in range(5):
        dt = T0 + timedelta(hours=12 + d * 24)
        sig_repo.upsert(
            _sig(f"H-{d}", SourceType.COMPLAINT, title="Healthy", ev_dt=dt, avail_dt=dt, flags=["src_sys:crm"])
        )
    # Late backlog ticketing feed (delayed 54h, p95 > 48h -> DEGRADED, all arrived by as_of=108h)
    for d in (0, 1, 2):
        ev = T0 + timedelta(days=d)
        av = ev + timedelta(hours=54)
        sig_repo.upsert(
            _sig(f"T-{d}", SourceType.ISSUE, title="Late ticket", ev_dt=ev, avail_dt=av, flags=["src_sys:tickets", "LATE_ARRIVAL"])
        )
    ts_repo.bulk_upsert([
        {
            "metric_id": "m1",
            "entity_id": "APP-1",
            "ts": T0.isoformat(),
            "value": 1.0,
            "unit": "pct",
            "available_at": T0.isoformat(),
        }
    ])
    raw_repo.insert(
        RawRecord(
            raw_id="RAW-Q1",
            source_type=SourceType.ISSUE,
            source_system="tickets",
            source_record_id="BAD-1",
            payload={},
            event_time=T0,
            available_at=T0,
            ingested_tick=T0,
            checksum="abc",
            status="QUARANTINED",
            quarantine_reasons=["BAD_TS"],
        )
    )

    as_of = T0 + timedelta(hours=36 + 72)
    dh = compute_data_health(raw_repo=raw_repo, signal_repo=sig_repo, timeseries_repo=ts_repo, as_of=as_of, rules=rules)
    assert dh["overall_status"] == "DEGRADED"
    feed_map = {f["source_system"]: f for f in dh["feeds"]}
    assert feed_map["siem"]["status"] == "SILENT"
    assert feed_map["tickets"]["status"] == "DEGRADED"
    assert feed_map["tickets"]["late_count"] == 3
    assert feed_map["tickets"]["quarantined_count"] == 1
    assert feed_map["crm"]["status"] == "HEALTHY"
    assert abs(feed_map["crm"]["volume_z"]) <= 3.0

    # T-RW-05c: DATA_GAP widens p_opt - p_pess and attaches DATA_GAP reason
    gs = GraphStore(eng, SQLiteAuditLog(eng))
    w_items = []
    f_res = compute_features(weighted_items=w_items, counter_items=[], sim_now=as_of, rules=rules, fm_id="FM-ATO", scope_entities={"APP-1"}, store=gs)
    s_res = score(f_res.features, rules, fm_id="FM-ATO")
    u_no_gap = compute_uncertainty(
        fm_id="FM-ATO",
        scope_entities={"APP-1"},
        weighted_items=w_items,
        counter_items=[],
        base_features=f_res,
        p_mid=s_res.p_mid,
        sim_now=as_of,
        rules=rules,
        data_gaps=[],
    )
    u_with_gap = compute_uncertainty(
        fm_id="FM-ATO",
        scope_entities={"APP-1"},
        weighted_items=w_items,
        counter_items=[],
        base_features=f_res,
        p_mid=s_res.p_mid,
        sim_now=as_of,
        rules=rules,
        data_gaps=[
            DataGap(
                entity_id="APP-1",
                metric_id="auth_errors",
                start=T0,
                end=T0 + timedelta(hours=12),
                expected_points=12,
                missing_points=12,
                reason="MISSING_POINTS",
            )
        ],
    )
    assert any(r.code == "DATA_GAP" for r in u_with_gap.reasons)
    assert (u_with_gap.p_opt - u_with_gap.p_pess) > (u_no_gap.p_opt - u_no_gap.p_pess)
