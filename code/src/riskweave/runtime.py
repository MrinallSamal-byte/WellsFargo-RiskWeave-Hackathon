"""Runtime dependency wiring and full-replay helper (PLAN.md §5.2–5.3)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.repositories import (
    EpisodeRepo,
    EvalRepo,
    HypothesisRepo,
    InsightRepo,
    LLMCallRepo,
    RawRepo,
    ReferenceRepo,
    ReviewRepo,
    SignalRepo,
    SimStateRepo,
    TimeseriesRepo,
)
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine
from riskweave.deps import AppContainer
from riskweave.detection.engine import DetectionEngine, DetectionRepos
from riskweave.explain.insight_builder import InsightBuilder, InsightRepos
from riskweave.graph.builder import GraphRepos, GraphService
from riskweave.graph.store import GraphStore
from riskweave.ingest.loader import ArrivalQueue, load_reference
from riskweave.ingest.service import IngestRepos, IngestService
from riskweave.llm import get_client
from riskweave.models.sim import TickSummary
from riskweave.pipeline import Pipeline
from riskweave.review.service import ReviewService
from riskweave.semantic.tfidf_matcher import SemanticMatcher
from riskweave.settings import Settings, compute_config_hash, load_rules
from riskweave.sim.clock import SimClock
from riskweave.sim.runner import SimRunner
from riskweave.temporal.service import TemporalRepos, TemporalService

logger = logging.getLogger(__name__)


class EventBroadcaster:
    """In-memory pub/sub for SSE /api/stream (PLAN.md §21)."""

    def __init__(self) -> None:
        self._subscribers: list[asyncio.Queue[dict[str, Any]]] = []

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    def publish(self, event_name: str, data: dict[str, Any]) -> None:
        msg = {"event": event_name, "data": data}
        for q in list(self._subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass


def build_runtime_services(
    *,
    settings: Settings,
    rules: dict[str, Any] | None = None,
    config_hash: str | None = None,
    do_reset: bool = True,
) -> dict[str, Any]:
    """Build and wire all RiskWeave backend services onto a SQLite engine."""
    cfg_dir = Path(settings.CONFIG_DIR)
    data_dir = Path(settings.DATASET_DIR)
    if rules is None:
        rules, _ = load_rules(cfg_dir)
    if config_hash is None:
        config_hash = compute_config_hash(cfg_dir)

    engine = get_engine(settings.DB_PATH)
    create_all(engine)
    audit = SQLiteAuditLog(engine)

    ref_repo = ReferenceRepo(engine)
    raw_repo = RawRepo(engine)
    sig_repo = SignalRepo(engine)
    ts_repo = TimeseriesRepo(engine)
    ep_repo = EpisodeRepo(engine)
    hyp_repo = HypothesisRepo(engine)
    ins_repo = InsightRepo(engine)
    rev_repo = ReviewRepo(engine)
    llm_repo = LLMCallRepo(engine)
    eval_repo = EvalRepo(engine)
    sim_repo = SimStateRepo(engine)

    refs = load_reference(data_dir)
    if refs:
        ref_repo.replace_all(refs, source_file=str(data_dir / "reference"))

    matcher = SemanticMatcher(config_dir=cfg_dir, reference_entities=refs, rules=rules)
    store = GraphStore(engine, audit)

    ingest = IngestService(
        IngestRepos(raw=raw_repo, signal=sig_repo, timeseries=ts_repo, reference=ref_repo),
        audit,
        rules,
        config_dir=cfg_dir,
        sim_end=settings.sim_end_dt,
    )
    temporal = TemporalService(
        TemporalRepos(timeseries=ts_repo, signal=sig_repo, episode=ep_repo, reference=ref_repo),
        audit,
        rules,
    )
    graph = GraphService(
        store,
        matcher,
        GraphRepos(reference=ref_repo, signal=sig_repo),
        audit,
        rules,
    )
    det_engine = DetectionEngine(
        store,
        temporal,
        DetectionRepos(signal=sig_repo, hypothesis=hyp_repo, insight=ins_repo),
        audit,
        rules,
        matcher=matcher,
        config_dir=cfg_dir,
        config_hash=config_hash,
    )
    builder = InsightBuilder(
        store,
        temporal,
        InsightRepos(signal=sig_repo, hypothesis=hyp_repo, insight=ins_repo, reference=ref_repo),
        audit,
        rules,
        config_dir=cfg_dir,
        engine=det_engine,
    )
    review = ReviewService(
        insight_repo=ins_repo,
        review_repo=rev_repo,
        graph=store,
        engine=det_engine,
        builder=builder,
        audit=audit,
    )
    queue = ArrivalQueue(data_dir, cfg_dir)
    broadcaster = EventBroadcaster()

    pipeline = Pipeline(
        ingest=ingest,
        temporal=temporal,
        graph=graph,
        detection=det_engine,
        explain=builder,
        audit=audit,
        queue=queue,
        config_hash=config_hash,
        broadcaster=broadcaster,
    )
    clock = SimClock(start=settings.sim_start_dt, end=settings.sim_end_dt, step=settings.SIM_STEP)

    def _on_reset() -> None:
        sig_repo.clear_cache()
        ts_repo.clear_cache()
        ingest.refresh_reference_cache()
        temporal.refresh_cache()
        graph.reset_state()
        det_engine.reset_state()
        pipeline.reset_pending()

    runner = SimRunner(
        pipeline=pipeline,
        clock=clock,
        engine=engine,
        audit=audit,
        dataset_dir=data_dir,
        config_dir=cfg_dir,
        on_reset=_on_reset,
    )

    if do_reset:
        runner.reset(seed=42)
        audit.append(
            "SYSTEM_STARTED",
            object_type="system",
            object_id="riskweave",
            payload={"config_hash": config_hash},
            sim_time=clock.now,
        )

    return {
        "engine": engine,
        "audit": audit,
        "rules": rules,
        "config_hash": config_hash,
        "matcher": matcher,
        "store": store,
        "ingest": ingest,
        "temporal": temporal,
        "graph": graph,
        "detection": det_engine,
        "builder": builder,
        "review": review,
        "pipeline": pipeline,
        "runner": runner,
        "broadcaster": broadcaster,
        "llm_client": get_client(settings),
        "repos": {
            "reference": ref_repo,
            "raw": raw_repo,
            "signal": sig_repo,
            "timeseries": ts_repo,
            "episode": ep_repo,
            "hypothesis": hyp_repo,
            "insight": ins_repo,
            "review": rev_repo,
            "llm": llm_repo,
            "eval": eval_repo,
            "sim": sim_repo,
        },
    }


def initialize_container(container: AppContainer) -> None:
    """Attach full runtime services onto FastAPI AppContainer at startup (<5s)."""
    services = build_runtime_services(
        settings=container.settings,
        rules=container.rules,
        config_hash=container.config_hash,
        do_reset=True,
    )
    container.runner = services["runner"]
    container.audit = services["audit"]
    container.engine = services["engine"]
    container.sim_now = services["runner"].clock.now
    container.services = services


async def run_warmup(container: AppContainer, target: datetime) -> None:
    """Replay up to AUTO_RUN_TO in a background worker thread without blocking /health."""
    try:
        await asyncio.to_thread(container.runner.run_until, target)
        container.sim_now = container.runner.clock.now
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Warm-up replay failed")
    finally:
        container.warming_up = False


def compute_determinism_hash(services: dict[str, Any]) -> str:
    """Compute SHA-256 hash over sorted snapshots and insights excluding wall-clock and LLM text (T-SIM-03)."""
    hyp_repo: HypothesisRepo = services["repos"]["hypothesis"]
    ins_repo: InsightRepo = services["repos"]["insight"]

    snaps = []
    for h in sorted(hyp_repo.list_hypotheses(), key=lambda x: x.hypothesis_id):
        for s in hyp_repo.history(h.hypothesis_id):
            snaps.append(
                {
                    "id": s.hypothesis_id,
                    "tick": s.tick.isoformat(),
                    "p_mid": s.p_mid,
                    "p_opt": s.p_opt,
                    "p_pess": s.p_pess,
                    "state": str(s.state),
                    "ev": s.evidence_ids,
                }
            )
    insights = []
    for ins in sorted(ins_repo.list_all(), key=lambda i: i.insight_id):
        insights.append(
            {
                "id": ins.insight_id,
                "ver": ins.version,
                "state": str(ins.state),
                "p_mid": ins.confidence.p_mid,
                "became": ins.timing.became_significant_at.isoformat() if ins.timing.became_significant_at else None,
            }
        )
    blob = json.dumps({"snapshots": snaps, "insights": insights}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def run_full_replay_for_test(
    *,
    dataset_dir: str | Path,
    config_dir: str | Path,
    db_path: str | Path,
    rules_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run a complete replay (90 days for dataset version A) in an isolated DB and return services + tick summaries."""
    settings = Settings(
        _env_file=None,
        DB_PATH=str(db_path),
        DATASET_DIR=str(dataset_dir),
        CONFIG_DIR=str(config_dir),
        AUTO_RUN_TO="",
        LLM_PROVIDER="none",
    )
    services = build_runtime_services(settings=settings, rules=rules_override, do_reset=True)
    runner: SimRunner = services["runner"]
    summaries: list[TickSummary] = runner.run_until(settings.sim_end_dt)
    services["tick_summaries"] = summaries
    services["determinism_hash"] = compute_determinism_hash(services)
    return services
