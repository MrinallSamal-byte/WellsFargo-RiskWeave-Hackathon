"""Semantic linker (Signal -> FailureMode INDICATES and Signal <-> Signal RELATED_TO, PLAN.md §11.5)."""

from __future__ import annotations

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


def _signal_text(signal: Signal) -> str:
    # Category is included only as weak text so mislabelled categories cannot dominate (EC-12)
    parts = [signal.title, signal.description]
    if signal.category:
        parts.append(signal.category)
    return " ".join(p for p in parts if p).strip()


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


class SemanticLinker:
    name = "semantic"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        if "EMPTY_TEXT" in signal.flags:
            return []
        text = _signal_text(signal)
        if not text:
            return []

        proposals: list[EdgeProposal] = []
        matches = ctx.matcher.all_fm_matches(text)
        has_entities = bool(_signal_entities(signal, ctx))
        for fm_id, conf, raw_sim, terms in matches:
            # EC-10: no entity at all -> semantic-only scaled by 0.7
            eff_conf = conf if has_entities else round(conf * 0.7, 4)
            if eff_conf <= 0.0:
                continue
            proposals.append(
                EdgeProposal(
                    src=signal.signal_id,
                    dst=fm_id,
                    rel="INDICATES",
                    confidence=eff_conf,
                    method=self.name,
                    evidence={"raw_sim": raw_sim, "matched_terms": terms},
                )
            )

        # Signal <-> Signal RELATED_TO within 14d and sharing entity or 1-hop dependency
        links_cfg = ctx.rules.get("links", {})
        rel_days = float(links_cfg.get("related_window_days", 14))
        rel_min = float(links_cfg.get("related_min_conf", 0.35))
        my_ents = _signal_entities(signal, ctx)
        if not my_ents:
            return proposals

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

        candidate_ids: set[str] = set()
        for ent in my_expanded:
            candidate_ids.update(ctx.entity_to_graph_signals.get(ent, ()))

        rel_proposals: list[EdgeProposal] = []
        for other_id in sorted(candidate_ids):
            if other_id == signal.signal_id:
                continue
            other = ctx.all_signals.get(other_id)
            if other is None:
                continue
            dt_days = abs((signal.event_time - other.event_time).total_seconds()) / 86400.0
            if dt_days > rel_days:
                continue
            other_ents = _signal_entities(other, ctx)
            if not (my_expanded & other_ents):
                continue
            direct_overlap = len(my_ents & other_ents) / max(1, len(my_ents | other_ents))
            hop_overlap = max(direct_overlap, 0.4)
            other_text = _signal_text(other)
            if not other_text:
                continue
            sim = ctx.matcher.similarity(text, other_text)
            if sim < 0.20:
                continue
            time_close = max(0.0, 1.0 - dt_days / rel_days)
            conf = 0.5 * sim + 0.3 * hop_overlap + 0.2 * time_close
            if conf >= rel_min:
                a, b = sorted((signal.signal_id, other_id))
                rel_proposals.append(
                    EdgeProposal(
                        src=a,
                        dst=b,
                        rel="RELATED_TO",
                        confidence=round(conf, 4),
                        method="semantic_related",
                        evidence={"sim": round(sim, 3), "dt_days": round(dt_days, 2)},
                    )
                )
        rel_proposals.sort(key=lambda p: (-p.confidence, p.src, p.dst))
        proposals.extend(rel_proposals[:5])

        return proposals
