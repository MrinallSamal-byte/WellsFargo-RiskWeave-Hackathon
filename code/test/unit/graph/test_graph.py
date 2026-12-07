"""Unit tests for temporal Knowledge Graph store, linkers, paths, and as-of views (T-KG-01..08)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import networkx as nx

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.graph.builder import GraphRepos, GraphService
from riskweave.graph.export import export_graph
from riskweave.graph.paths import precompute_entity_to_fm_paths
from riskweave.graph.reasoning import link_info
from riskweave.graph.store import GraphStore
from riskweave.ingest.loader import load_reference
from riskweave.ingest.service import IngestRepos, IngestService
from riskweave.models.common import SourceType
from riskweave.models.records import Signal
from riskweave.semantic.tfidf_matcher import SemanticMatcher
from riskweave.settings import load_rules


def _setup_graph(tmp_path: Path, repo_root: Path):
    engine = get_engine(tmp_path / "kg.db")
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    synth_dir = repo_root / "code" / "data" / "synthetic"
    cfg_dir = repo_root / "code" / "config"
    refs = load_reference(synth_dir)
    ref_repo = ReferenceRepo(engine)
    ref_repo.replace_all(refs)
    sig_repo = SignalRepo(engine)
    rules, _ = load_rules(cfg_dir)
    matcher = SemanticMatcher(config_dir=cfg_dir, reference_entities=refs, rules=rules)
    store = GraphStore(engine, audit)
    svc = GraphService(store, matcher, GraphRepos(reference=ref_repo, signal=sig_repo), audit, rules)
    ingest = IngestService(
        IngestRepos(raw=RawRepo(engine), signal=sig_repo, timeseries=TimeseriesRepo(engine), reference=ref_repo),
        audit,
        rules,
        config_dir=cfg_dir,
    )
    return svc, store, sig_repo, ingest


def test_T_KG_01_04_reference_layer_versioning_asof_and_export(tmp_path: Path, repo_root: Path) -> None:
    svc, store, _, _ = _setup_graph(tmp_path, repo_root)
    t0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    svc.ensure_reference_layer(t0)

    stats = store.stats()
    assert stats["nodes_by_type"]["Application"] == 11
    assert stats["nodes_by_type"]["FailureMode"] == 6
    assert stats["nodes_by_type"]["Control"] == 9
    assert stats["edges_by_rel"]["DEPENDS_ON"] == 17

    # T-KG-04: Temporal edge versioning & as_of
    t1 = t0 + timedelta(days=1)
    t2 = t0 + timedelta(days=2)
    eid, _ = store.upsert_edge("APP-MOB", "FM-ATO", "INDICATES", 0.4, "test_m", sim_now=t1)
    store.upsert_edge("APP-MOB", "FM-ATO", "INDICATES", 0.8, "test_m", sim_now=t2)

    g_at_t1 = store.as_of(t1)
    assert g_at_t1["APP-MOB"]["FM-ATO"][eid]["confidence"] == 0.4
    g_at_t2 = store.as_of(t2)
    assert g_at_t2["APP-MOB"]["FM-ATO"][eid]["confidence"] == 0.8

    # Export JSON / GraphML / Cypher
    j_str, _ = export_graph(store, fmt="json")
    assert "APP-MOB" in j_str
    gml_str, _ = export_graph(store, fmt="graphml")
    assert "<graphml" in gml_str
    cyp_str, _ = export_graph(store, fmt="cypher")
    assert "MERGE" in cyp_str


def test_T_KG_05_path_relevance_exact_value() -> None:
    g = nx.MultiDiGraph()
    g.add_node("APP-A", node_type="Application", label="A")
    g.add_node("APP-B", node_type="Application", label="B")
    g.add_node("CTL-1", node_type="Control", label="C")
    g.add_node("FM-1", node_type="FailureMode", label="F")
    g.add_edge("APP-A", "APP-B", rel="DEPENDS_ON", confidence=1.0)
    g.add_edge("CTL-1", "APP-B", rel="OPERATES_ON", confidence=1.0)
    g.add_edge("CTL-1", "FM-1", rel="MITIGATES", confidence=1.0)

    paths = precompute_entity_to_fm_paths(g, max_hops=4, hop_decay=0.75, depends_on_factor=0.80)
    # APP-A -> APP-B (0.8) -> CTL-1 (1.0) -> FM-1 (1.0): 3 hops -> prod=0.8 * 0.75^2 = 0.45
    ep = paths[("APP-A", "FM-1")]
    assert ep.path == ["APP-A", "APP-B", "CTL-1", "FM-1"]
    assert abs(ep.score - 0.45) < 1e-5


def test_T_KG_02_03_06_07_08_linkers_idempotency_explained_and_contradiction(tmp_path: Path, repo_root: Path) -> None:
    svc, store, sig_repo, _ = _setup_graph(tmp_path, repo_root)
    t0 = datetime(2026, 10, 14, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=3)

    # Entity inference complaint without app + Semantic + GraphPath
    comp = Signal(
        signal_id="SIG-cmp1",
        source_type=SourceType.COMPLAINT,
        source_record_id="CMP-1",
        version=1,
        title="P2P complaint",
        description="Unrecognised P2P transfer after new device login",
        severity=0.4,
        status="Open",
        event_time=t0 + timedelta(hours=10),
        available_at=t0 + timedelta(hours=11),
        entity_refs={},
    )
    sig_repo.upsert(comp)

    # Campaign BusinessEvent + matching promo complaint -> EXPLAINED_BY (T-KG-06)
    be = Signal(
        signal_id="SIG-be1",
        source_type=SourceType.BUSINESS_EVENT,
        source_record_id="EVT-1",
        version=1,
        title="Festive cashback week promotional campaign",
        description="Promotional cashback campaign on payment apps",
        category="campaign",
        severity=0.2,
        status="campaign",
        event_time=t0,
        event_end=t0 + timedelta(days=2),
        available_at=t0 - timedelta(days=1),
        entity_refs={"application": ["APP-MKT", "APP-PGW"]},
        metrics={"expected_volume_uplift_pct": 60.0},
    )
    promo_cmp = Signal(
        signal_id="SIG-cmp2",
        source_type=SourceType.COMPLAINT,
        source_record_id="CMP-2",
        version=1,
        title="Promotions complaint",
        description="Festive cashback promo reward not credited yet",
        severity=0.4,
        status="Open",
        event_time=t0 + timedelta(hours=12),
        available_at=t0 + timedelta(hours=13),
        entity_refs={"application": ["APP-MKT"]},
    )
    sig_repo.upsert(be)
    sig_repo.upsert(promo_cmp)

    # T-KG-07: Contradiction (Effective control test covering earlier period vs Incident)
    inc = Signal(
        signal_id="SIG-inc1",
        source_type=SourceType.INCIDENT,
        source_record_id="INC-1",
        version=1,
        title="Tokenisation vendor timeouts",
        description="Card auth timeouts on VND-TKV",
        severity=0.5,
        status="Resolved",
        event_time=t0 + timedelta(days=1),
        available_at=t0 + timedelta(days=1, hours=1),
        entity_refs={"application": ["APP-CRD"], "vendor": ["VND-TKV"]},
    )
    ct_stale = Signal(
        signal_id="SIG-ct1",
        source_type=SourceType.CONTROL_TEST,
        source_record_id="CT-STALE",
        version=1,
        title="Control test CTL-TPV-01: Effective",
        description="Vendor SLA monitoring effective for sample period D22-D31",
        severity=0.0,
        status="Effective",
        event_time=t0 + timedelta(days=2),
        available_at=t0 + timedelta(days=2, hours=1),
        entity_refs={"control": ["CTL-TPV-01"]},
    )
    sig_repo.upsert(inc)
    sig_repo.upsert(ct_stale)

    svc.apply(["SIG-cmp1", "SIG-be1", "SIG-cmp2", "SIG-inc1", "SIG-ct1"], t1)

    # Verify T-KG-03 EntityInference inferred PRC-P2P + FM-ATO link
    info = link_info(store, "SIG-cmp1", "FM-ATO")
    assert info is not None and info.confidence >= 0.30
    assert any(d == "PRC-P2P" for _, d, ed in store.g.out_edges("SIG-cmp1", data=True) if ed.get("rel") == "AFFECTS")

    # Verify T-KG-06 EXPLAINED_BY
    assert store.g.has_edge("SIG-cmp2", "SIG-be1")
    assert any(ed.get("rel") == "EXPLAINED_BY" for ed in store.g["SIG-cmp2"]["SIG-be1"].values())

    # Verify T-KG-07 CONTRADICTS
    assert store.g.has_edge("SIG-ct1", "SIG-inc1")
    assert any(ed.get("rel") == "CONTRADICTS" for ed in store.g["SIG-ct1"]["SIG-inc1"].values())

    # T-KG-08: Edge idempotency on re-run
    edges_before = store.g.number_of_edges()
    svc.apply(["SIG-cmp1", "SIG-be1", "SIG-cmp2", "SIG-inc1", "SIG-ct1"], t1 + timedelta(hours=1))
    assert store.g.number_of_edges() == edges_before
