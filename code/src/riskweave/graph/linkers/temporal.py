"""Temporal linker creating PRECEDES and candidate INTRODUCED_BY edges (PLAN.md §11.7)."""

from __future__ import annotations

import math

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


def _signal_entities(signal: Signal, ctx: LinkerContext) -> set[str]:
    cached = ctx.signal_entities_map.get(signal.signal_id)
    if cached is not None:
        return cached
    ents: set[str] = set()
    if signal.signal_id in ctx.store.g:
        for _, dst, data in ctx.store.g.out_edges(signal.signal_id, data=True):
            if data.get("rel") in {"AFFECTS", "TESTS", "OBSERVES"}:
                ents.add(dst)
    for vals in signal.entity_refs.values():
        ents.update(vals)
    ctx.signal_entities_map[signal.signal_id] = ents
    return ents


def _fm_links(signal_id: str, ctx: LinkerContext, min_link: float) -> dict[str, float]:
    cached = ctx.fm_links_by_signal.get(signal_id)
    if cached is not None:
        return cached
    out: dict[str, float] = {}
    if signal_id in ctx.store.g:
        for _, dst, data in ctx.store.g.out_edges(signal_id, data=True):
            if data.get("rel") == "INDICATES" and data.get("method") == "combined":
                conf = float(data.get("confidence", 0.0))
                if conf >= min_link:
                    out[dst] = conf
    ctx.fm_links_by_signal[signal_id] = out
    return out


class TemporalLinker:
    name = "temporal"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        links_cfg = ctx.rules.get("links", {})
        min_link = float(links_cfg.get("min_support_link", 0.30))
        precedes_days = float(links_cfg.get("precedes_window_days", 7))
        precedes_decay = float(links_cfg.get("precedes_decay_days", 3.0))
        intro_hours = float(links_cfg.get("introduced_by_hours", 72))
        intro_decay = float(links_cfg.get("introduced_by_decay_hours", 48.0))
        min_edge_conf = float(links_cfg.get("min_edge_confidence", 0.15))

        my_ents = _signal_entities(signal, ctx)
        if not my_ents:
            return []

        my_expanded = set(my_ents)
        for ent in my_ents:
            if ent in ctx.entity_1hop_cache:
                my_expanded.update(ctx.entity_1hop_cache[ent])
            elif ent in ctx.store.g:
                nbrs: set[str] = set()
                for _, dst, data in ctx.store.g.out_edges(ent, data=True):
                    if data.get("rel") in {"DEPENDS_ON", "SUPPORTS"}:
                        nbrs.add(dst)
                for src_e, _, data in ctx.store.g.in_edges(ent, data=True):
                    if data.get("rel") in {"DEPENDS_ON", "OPERATES_ON"}:
                        nbrs.add(src_e)
                ctx.entity_1hop_cache[ent] = nbrs
                my_expanded.update(nbrs)

        my_fms = _fm_links(signal.signal_id, ctx, min_link)
        proposals: list[EdgeProposal] = []

        # 1. PRECEDES between signals linked to same FM within 7d (only check peers sharing entities)
        peer_ids: set[str] = set()
        for ent in my_expanded:
            peer_ids.update(ctx.entity_to_graph_signals.get(ent, ()))

        prec_proposals: list[EdgeProposal] = []
        for other_id in sorted(peer_ids):
            if other_id == signal.signal_id:
                continue
            other = ctx.all_signals.get(other_id)
            if other is None:
                continue
            dt_sec = (other.event_time - signal.event_time).total_seconds()
            if dt_sec == 0:
                continue
            other_ents = _signal_entities(other, ctx)
            if not (my_expanded & other_ents):
                continue

            if abs(dt_sec) / 86400.0 <= precedes_days and my_fms:
                other_fms = _fm_links(other_id, ctx, min_link)
                shared_fms = set(my_fms.keys()) & set(other_fms.keys())
                for fm_id in sorted(shared_fms):
                    dt_days = abs(dt_sec) / 86400.0
                    conf = my_fms[fm_id] * other_fms[fm_id] * math.exp(-dt_days / precedes_decay)
                    if conf >= min_edge_conf:
                        src_node, dst_node = (
                            (signal.signal_id, other_id) if dt_sec > 0 else (other_id, signal.signal_id)
                        )
                        prec_proposals.append(
                            EdgeProposal(
                                src=src_node,
                                dst=dst_node,
                                rel="PRECEDES",
                                confidence=round(conf, 4),
                                method=self.name,
                                evidence={"fm_id": fm_id, "dt_days": round(dt_days, 2)},
                            )
                        )
        prec_proposals.sort(key=lambda p: (-p.confidence, p.src, p.dst))
        proposals.extend(prec_proposals[:8])

        # 2. Candidate INTRODUCED_BY: Defect/AnomalyEpisode/Incident -> Change within 0..72h before
        harm_types = {SourceType.DEFECT, SourceType.ANOMALY_EPISODE, SourceType.INCIDENT}
        changes = ctx.signals_by_type.get(str(SourceType.CHANGE), [])
        if signal.source_type in harm_types:
            for chg in changes:
                if chg.signal_id not in ctx.store.g:
                    continue
                dh = (signal.event_time - chg.event_time).total_seconds() / 3600.0
                if 0.0 <= dh <= intro_hours:
                    chg_ents = _signal_entities(chg, ctx)
                    if my_expanded & chg_ents:
                        conf = 0.60 * math.exp(-dh / intro_decay)
                        if conf >= min_edge_conf:
                            proposals.append(
                                EdgeProposal(
                                    src=signal.signal_id,
                                    dst=chg.signal_id,
                                    rel="INTRODUCED_BY",
                                    confidence=round(conf, 4),
                                    method=self.name,
                                    evidence={"dt_hours": round(dh, 2), "candidate": True},
                                )
                            )
        elif signal.source_type == SourceType.CHANGE:
            for ht in harm_types:
                for harm in ctx.signals_by_type.get(str(ht), []):
                    if harm.signal_id not in ctx.store.g:
                        continue
                    dh = (harm.event_time - signal.event_time).total_seconds() / 3600.0
                    if 0.0 <= dh <= intro_hours:
                        harm_ents = _signal_entities(harm, ctx)
                        if my_expanded & harm_ents:
                            conf = 0.60 * math.exp(-dh / intro_decay)
                            if conf >= min_edge_conf:
                                proposals.append(
                                    EdgeProposal(
                                        src=harm.signal_id,
                                        dst=signal.signal_id,
                                        rel="INTRODUCED_BY",
                                        confidence=round(conf, 4),
                                        method=self.name,
                                        evidence={"dt_hours": round(dh, 2), "candidate": True},
                                    )
                                )

        return proposals
