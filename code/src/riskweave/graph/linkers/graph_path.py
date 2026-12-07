"""Graph-path relevance linker and combined noisy-OR INDICATES computation (PLAN.md §11.6)."""

from __future__ import annotations

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


def _is_non_adverse_health_record(signal: Signal) -> bool:
    """Return True for steady healthy controls/KRIs/positive notices that must not indicate risk."""
    st_low = (signal.status or "").strip().lower()
    if signal.source_type == SourceType.CONTROL_TEST and st_low in {"effective", "not applicable"}:
        return True
    if signal.source_type == SourceType.KRI and st_low == "green" and "RISING_KRI" not in signal.flags:
        return True
    if signal.source_type == SourceType.BUSINESS_EVENT:
        cat = (signal.category or "").strip().lower()
        txt = f"{signal.title} {signal.description}".lower()
        if cat == "vendor_notice" and ("operational" in txt or "no incident" in txt):
            return True
        if cat in {"campaign", "holiday", "market"}:
            return True
    if signal.source_type == SourceType.CHANGE and "PLANNED_EVENT" in signal.flags:
        return True
    return False


class GraphPathLinker:
    name = "graph"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        g = ctx.store.g
        src = signal.signal_id
        if src not in g:
            return []
        if not signal.retracted and _is_non_adverse_health_record(signal):
            return []

        links_cfg = ctx.rules.get("links", {})
        hop_decay = float(links_cfg.get("hop_decay", 0.75))
        min_conf = float(links_cfg.get("min_edge_confidence", 0.15))

        # Collect direct entity attachment confidences from signal -> entity
        entity_confs: dict[str, tuple[float, str]] = {}
        for _, dst, data in g.out_edges(src, data=True):
            if data.get("rel") in {"AFFECTS", "TESTS", "OBSERVES"}:
                c = float(data.get("confidence", 0.0))
                ntype = str(g.nodes.get(dst, {}).get("node_type", ""))
                prev_c, _ = entity_confs.get(dst, (0.0, ntype))
                if c >= prev_c:
                    entity_confs[dst] = (c, ntype)

        # Compute g(s, f) for every FailureMode
        fm_ids = sorted(
            nid for nid, data in g.nodes(data=True) if data.get("node_type") == "FailureMode"
        )
        proposals: list[EdgeProposal] = []

        # Pre-read explicit & semantic INDICATES edges already proposed/present for this signal
        explicit_by_fm: dict[str, float] = {}
        semantic_by_fm: dict[str, tuple[float, list[str]]] = {}
        for _, dst, data in g.out_edges(src, data=True):
            if data.get("rel") != "INDICATES":
                continue
            meth = str(data.get("method", ""))
            conf = float(data.get("confidence", 0.0))
            if meth in {"explicit", "explicit_kri"}:
                explicit_by_fm[dst] = max(explicit_by_fm.get(dst, 0.0), conf)
            elif meth == "semantic":
                terms = list(data.get("evidence", {}).get("matched_terms", []))
                prev_c, prev_t = semantic_by_fm.get(dst, (0.0, []))
                if conf >= prev_c:
                    semantic_by_fm[dst] = (conf, terms or prev_t)

        for fm_id in fm_ids:
            best_g = 0.0
            best_path: list[str] = []
            for ent_id, (ent_conf, ntype) in sorted(entity_confs.items()):
                ep = ctx.best_entity_paths.get((ent_id, fm_id))
                if ep is None:
                    continue
                # Direct control/KRI entities carry full structural relevance; indirect app/process
                # structural hops are damped by 0.50; direct Vendor -> KRI -> FM carries 0.85 so vendor records still connect cleanly.
                type_scale = 1.0 if ntype in {"Control", "KRIDefinition"} else (0.85 if ntype == "Vendor" else 0.50)
                cand = ent_conf * ep.score * hop_decay * type_scale
                if cand > best_g:
                    best_g = cand
                    best_path = [src] + list(ep.path)

            if best_g >= min_conf:
                proposals.append(
                    EdgeProposal(
                        src=src,
                        dst=fm_id,
                        rel="INDICATES",
                        confidence=round(best_g, 4),
                        method="graph",
                        evidence={"path": best_path},
                    )
                )

            c_exp = explicit_by_fm.get(fm_id, 0.0)
            c_sem, matched_terms = semantic_by_fm.get(fm_id, (0.0, []))
            if c_exp == 0.0 and c_sem == 0.0 and best_g == 0.0:
                continue

            combined = 1.0 - (1.0 - c_exp) * (1.0 - c_sem) * (1.0 - 0.8 * best_g)
            if "UNRESOLVED_ENTITY" in signal.flags:
                combined *= 0.5
            if signal.retracted:
                combined = 0.0

            if combined >= min_conf or signal.retracted:
                path_out = best_path if best_path else [src, fm_id]
                proposals.append(
                    EdgeProposal(
                        src=src,
                        dst=fm_id,
                        rel="INDICATES",
                        confidence=round(combined, 4),
                        method="combined",
                        evidence={
                            "explicit": round(c_exp, 4),
                            "semantic": round(c_sem, 4),
                            "graph": round(best_g, 4),
                            "path": path_out,
                            "matched_terms": matched_terms,
                        },
                    )
                )

        return proposals
