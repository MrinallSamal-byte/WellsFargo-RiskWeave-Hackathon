"""Per-tick pipeline orchestrator (PLAN.md §5.2, AGENTS.md §5)."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Protocol

from riskweave.models import (
    GraphDelta,
    IngestResult,
    SourceType,
    TemporalResult,
    TickResult,
    TickSummary,
)

logger = logging.getLogger(__name__)


class ArrivalQueueLike(Protocol):
    def pop_until(self, t: datetime) -> dict[SourceType, list[dict[str, Any]]]: ...


class IngestServiceLike(Protocol):
    def ingest(
        self,
        records: list[dict[str, Any]],
        source_type: SourceType,
        *,
        sim_now: datetime,
    ) -> IngestResult: ...


class TemporalServiceLike(Protocol):
    def update(self, touched_series: set[tuple[str, str]], sim_now: datetime) -> TemporalResult: ...


class GraphServiceLike(Protocol):
    def apply(
        self,
        signal_ids: list[str],
        sim_now: datetime,
        recompute_from: datetime | None = None,
    ) -> GraphDelta: ...


class DetectionEngineLike(Protocol):
    def run_tick(
        self,
        sim_now: datetime,
        delta: GraphDelta,
        temporal: TemporalResult,
        *,
        late_ids: list[str] | None = None,
    ) -> TickResult: ...


class InsightBuilderLike(Protocol):
    def build(self, hypothesis_id: str, sim_now: datetime) -> Any: ...


class AuditLike(Protocol):
    def append(
        self,
        event_type: str,
        *,
        object_type: str,
        object_id: str,
        payload: dict[str, Any],
        actor: str = "system",
        sim_time: datetime | None = None,
    ) -> int: ...


class Pipeline:
    """Executes the seven-stage per-tick RiskWeave pipeline (PLAN.md §5.2)."""

    def __init__(
        self,
        *,
        ingest: IngestServiceLike,
        temporal: TemporalServiceLike,
        graph: GraphServiceLike,
        detection: DetectionEngineLike,
        explain: InsightBuilderLike,
        audit: AuditLike,
        queue: ArrivalQueueLike,
        config_hash: str = "",
        broadcaster: Any | None = None,
    ) -> None:
        self.ingest = ingest
        self.temporal = temporal
        self.graph = graph
        self.detection = detection
        self.explain = explain
        self.audit = audit
        self.queue = queue
        self.config_hash = config_hash
        self.broadcaster = broadcaster
        self._pending_ids: list[str] = []
        self._pending_late: list[str] = []
        self._pending_series: set[tuple[str, str]] = set()

    def reset_pending(self) -> None:
        """Forget live records that were waiting for the next tick (PLAN.md §19)."""
        self._pending_ids, self._pending_late, self._pending_series = [], [], set()

    def submit_live(self, source_type: Any, records: list[dict[str, Any]], sim_now: datetime) -> Any:
        """Ingest records sent between ticks and link them into the graph (PLAN.md §5.2, §10.2).

        Scoring is left to the next tick on purpose: persistence and stability counters count ticks, so scoring the
        same day twice would let an upload advance them.
        """
        res = self.ingest.ingest(records, source_type, sim_now=sim_now, from_api=True)
        changed = list(res.changed_ids or res.accepted_ids)
        if not changed and not res.touched_series:
            return res
        temporal_res = self.temporal.update(res.touched_series, sim_now)
        episode_ids = [s.signal_id for s in [*temporal_res.opened, *temporal_res.extended, *temporal_res.closed]]
        linked = list(dict.fromkeys(changed + episode_ids))
        self.graph.apply(linked, sim_now, recompute_from=sim_now if res.late_ids else None)
        self._pending_ids.extend(linked)
        self._pending_late.extend(res.late_ids)
        self._pending_series.update(res.touched_series)
        return res

    def run_tick(self, sim_now: datetime) -> TickSummary:
        """Run one deterministic tick up to sim_now and return its TickSummary."""
        started = time.perf_counter()
        tick_id = sim_now.isoformat().replace("+00:00", "Z")
        self.audit.append(
            "TICK_STARTED",
            object_type="sim_tick",
            object_id=tick_id,
            payload={"sim_now": tick_id, "config_hash": self.config_hash},
            sim_time=sim_now,
        )

        # 1. Collect due records from arrival queue
        batches = self.queue.pop_until(sim_now)

        # 2. Ingest per source type in sorted order for determinism
        ingested_count = 0
        quarantined_count = 0
        duplicates_count = 0
        telemetry_rows = 0
        changed_signal_ids: list[str] = []
        late_ids: list[str] = []
        touched_series: set[tuple[str, str]] = set()

        for source_type in sorted(batches.keys(), key=lambda s: str(s)):
            rows = batches[source_type]
            if not rows:
                continue
            res = self.ingest.ingest(rows, source_type, sim_now=sim_now)
            ingested_count += len(res.accepted_ids)
            quarantined_count += len(res.quarantined)
            duplicates_count += res.duplicates
            telemetry_rows += res.telemetry_rows
            changed_signal_ids.extend(res.changed_ids or res.accepted_ids)
            late_ids.extend(res.late_ids)
            touched_series.update(res.touched_series)

        changed_signal_ids.extend(self._pending_ids)
        late_ids.extend(self._pending_late)
        touched_series.update(self._pending_series)
        self.reset_pending()

        # 3. Temporal analytics update
        temporal_res = self.temporal.update(touched_series, sim_now)
        episode_signal_ids = [s.signal_id for s in temporal_res.opened] + [
            s.signal_id for s in temporal_res.extended
        ] + [s.signal_id for s in temporal_res.closed]
        all_changed_signals = list(dict.fromkeys(changed_signal_ids + episode_signal_ids))

        # 4. Graph update (incremental + recompute window when late records arrive)
        recompute_from: datetime | None = None
        if late_ids:
            recompute_from = sim_now
        graph_delta = self.graph.apply(all_changed_signals, sim_now, recompute_from=recompute_from)

        # 5. Detection scoring + state machine + novel discovery
        det_res = self.detection.run_tick(sim_now, graph_delta, temporal_res, late_ids=late_ids)

        # 6. Explainability / insight building
        insights_updated: list[str] = []
        for hyp_id in det_res.insights_to_build:
            insight = self.explain.build(hyp_id, sim_now)
            if insight is not None and hasattr(insight, "insight_id"):
                insights_updated.append(insight.insight_id)

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        summary = TickSummary(
            tick=sim_now,
            ingested_count=ingested_count,
            quarantined_count=quarantined_count,
            duplicates_count=duplicates_count,
            telemetry_rows=telemetry_rows,
            episodes_opened=len(temporal_res.opened),
            episodes_closed=len(temporal_res.closed),
            edges_created=len(graph_delta.edges_created),
            edges_updated=len(graph_delta.edges_updated),
            hypotheses_scored=len(det_res.snapshots),
            transitions=det_res.transitions,
            insights_updated=insights_updated,
            duration_ms=duration_ms,
            config_hash=self.config_hash,
        )

        # 7. Publish & audit completion
        self.audit.append(
            "TICK_COMPLETED",
            object_type="sim_tick",
            object_id=tick_id,
            payload=summary.model_dump(mode="json"),
            sim_time=sim_now,
        )
        if self.broadcaster is not None:
            self.broadcaster.publish("tick_completed", summary.model_dump(mode="json"))

        return summary
