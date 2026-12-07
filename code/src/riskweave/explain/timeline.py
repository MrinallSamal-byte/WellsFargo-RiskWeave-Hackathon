"""Insight timeline payload builder (PLAN.md §15.2, AGENTS.md §5)."""

from __future__ import annotations

from typing import Any

from riskweave.db.repositories import EpisodeRepo, HypothesisRepo, InsightRepo, SignalRepo
from riskweave.graph.reasoning import is_explained_by
from riskweave.graph.store import GraphStore
from riskweave.models.common import HypothesisState, SourceType
from riskweave.models.insight import (
    TimelineBand,
    TimelinePayload,
    TimelineScorePoint,
    TimelineSwimlaneMarker,
    TimelineTransitionMarker,
)
from riskweave.temporal.service import TemporalService


def build_timeline(
    *,
    insight_id: str,
    insight_repo: InsightRepo,
    hyp_repo: HypothesisRepo,
    signal_repo: SignalRepo,
    episode_repo: EpisodeRepo,
    graph: GraphStore,
    temporal: TemporalService,
    rules: dict[str, Any],
) -> TimelinePayload | None:
    """Assemble swimlane markers, score curve, thresholds, bands, and transitions."""
    ins = insight_repo.get(insight_id)
    if ins is None:
        return None

    snapshots = hyp_repo.history(ins.hypothesis_id)
    score_curve = [
        TimelineScorePoint(
            tick=s.tick,
            p_mid=s.p_mid,
            p_opt=s.p_opt,
            p_pess=s.p_pess,
            ci_low=s.ci_low,
            ci_high=s.ci_high,
            state=s.state,
        )
        for s in snapshots
    ]

    transitions: list[TimelineTransitionMarker] = []
    prev_state = HypothesisState.NONE
    for s in snapshots:
        if s.state != prev_state:
            transitions.append(TimelineTransitionMarker(tick=s.tick, from_state=prev_state, to_state=s.state))
            prev_state = s.state

    markers: list[TimelineSwimlaneMarker] = []
    for ev in ins.evidence:
        delay_d = max(0.0, (ev.available_at - ev.event_time).total_seconds() / 86400.0)
        sig = signal_repo.get(ev.signal_id)
        markers.append(
            TimelineSwimlaneMarker(
                signal_id=ev.signal_id,
                source_type=ev.source_type,
                source_record_id=ev.source_record_id,
                title=ev.title,
                event_time=ev.event_time,
                available_at=ev.available_at,
                weight=ev.weight,
                severity=ev.severity,
                flags=ev.flags,
                disputed=ev.disputed,
                retracted=(sig.retracted if sig else False),
                late_delay_days=round(delay_d, 2),
            )
        )

    bands: list[TimelineBand] = []
    # Recovery / data gap / explained-by business event bands
    scope_entities = [e.id for e in ins.affected_entities]
    start_t = ins.timing.first_signal_at
    end_t = ins.timing.as_of
    for gap in temporal.gaps(scope_entities, None, start_t, end_t):
        bands.append(
            TimelineBand(
                kind="DATA_GAP",
                label=f"Missing {gap.metric_id} ({gap.entity_id})",
                start=gap.start,
                end=gap.end,
            )
        )
    for ep in episode_repo.list_all():
        if ep.entity_id in scope_entities and ep.recurrence > 0 and ep.end is not None:
            bands.append(
                TimelineBand(
                    kind="RECOVERY",
                    label=f"Recovery / recurrence on {ep.entity_id} ({ep.metric_or_key})",
                    start=ep.start,
                    end=ep.end,
                )
            )
    seen_be: set[str] = set()
    for ev in ins.evidence:
        expl, _, lbl = is_explained_by(graph, ev.signal_id)
        if expl and lbl not in seen_be:
            seen_be.add(lbl)
            bands.append(
                TimelineBand(
                    kind="BUSINESS_EVENT",
                    label=f"Explained by {lbl}",
                    start=ev.event_time,
                    end=ev.available_at,
                )
            )

    th = rules.get("thresholds", {})
    return TimelinePayload(
        insight_id=ins.insight_id,
        thresholds={
            "emerge": float(th.get("emerge", 0.70)),
            "watch": float(th.get("watch", 0.30)),
            "downgrade": float(th.get("downgrade", 0.50)),
        },
        became_significant_at=ins.timing.became_significant_at,
        markers=markers,
        score_curve=score_curve,
        transitions=transitions,
        bands=bands,
    )
