"""Novel pattern discovery over unexplained residual signal communities (PLAN.md §14, EO-4)."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import networkx as nx

from riskweave.db.repositories import SignalRepo
from riskweave.detection.evidence import DERIVED_TYPES, compute_evidence_weight, counted_source_type
from riskweave.detection.features import compute_features
from riskweave.detection.gates import evaluate_gates
from riskweave.detection.scoring import score
from riskweave.graph.reasoning import signal_entities
from riskweave.graph.store import GraphStore
from riskweave.models.common import HypothesisState, SourceType
from riskweave.models.detection import HypothesisSnapshot
from riskweave.models.graph import LinkInfo
from riskweave.models.insight import NovelPatternMeta, RiskThemeRef
from riskweave.models.records import Signal
from riskweave.semantic.tfidf_matcher import SemanticMatcher


_FILLER = frozenset(
    "a an and are as at be been but by for from had has have in into is it its more no not of on one or over per "
    "some than that the their then there this to two via was were when which while with after all before new".split()
)

@dataclass
class NovelCluster:
    hypothesis_id: str
    scope_key: str
    scope_entities: list[str]
    signals: list[Signal]
    snapshot: HypothesisSnapshot
    meta: NovelPatternMeta


class NovelDiscovery:
    """Discovers emerging clusters among signals poorly explained by known failure modes."""

    def __init__(self, rules: dict[str, Any], matcher: SemanticMatcher) -> None:
        self.rules = rules
        self.matcher = matcher
        # Track previous tick communities for 2-tick stability guard (EC-39)
        self._prev_communities: list[tuple[str, set[str], int]] = []

    def reset(self) -> None:
        self._prev_communities.clear()

    def discover(
        self,
        *,
        store: GraphStore,
        signal_repo: SignalRepo,
        sim_now: datetime,
        config_hash: str,
    ) -> list[NovelCluster]:
        novel_cfg = self.rules.get("novel", {})
        max_link = float(novel_cfg.get("residual_max_link", 0.40))
        lookback = int(novel_cfg.get("lookback_days", 14))
        min_w = float(novel_cfg.get("min_item_weight", 0.10))
        max_days = float(novel_cfg.get("affinity_max_days", 5))
        min_aff = float(novel_cfg.get("affinity_min_weight", 0.30))
        min_size = int(novel_cfg.get("min_size", 4))
        min_types = int(novel_cfg.get("min_types", 3))
        min_span = float(novel_cfg.get("min_span_days", 3))
        min_mass = float(novel_cfg.get("min_mass", 1.2))
        bias_novel = float(novel_cfg.get("bias", -3.5))
        show_thresh = float(novel_cfg.get("show_threshold", 0.60))
        seed = int(novel_cfg.get("louvain_seed", 42))
        resolution = float(novel_cfg.get("louvain_resolution", 1.0))
        stable_ticks = int(novel_cfg.get("stable_ticks", 2))
        comm_j = float(novel_cfg.get("community_jaccard", 0.40))

        start = sim_now - timedelta(days=lookback)
        sigs = signal_repo.list_window(start=start, end=sim_now, available_until=sim_now)
        fm_ids = sorted(
            nid for nid, data in store.g.nodes(data=True) if data.get("node_type") == "FailureMode"
        )

        from riskweave.graph.reasoning import is_explained_by

        # 1. Residual pool: in KG, unexplained by BusinessEvent, adverse, and poorly matched to ALL known FMs
        residuals: list[tuple[Signal, float, set[str]]] = []
        for s in sorted(sigs, key=lambda x: (x.event_time, x.signal_id)):
            if s.retracted or s.signal_id not in store.g:
                continue
            st_low = (s.status or "").strip().lower()
            if s.source_type == SourceType.CONTROL_TEST and st_low in {"effective", "not applicable"}:
                continue
            if s.source_type == SourceType.KRI and st_low == "green" and "RISING_KRI" not in s.flags:
                continue
            if s.source_type in {SourceType.CHANGE, SourceType.BUSINESS_EVENT}:
                continue
            if is_explained_by(store, s.signal_id)[0]:
                continue
            max_fm_link = 0.0
            for fm_id in fm_ids:
                if store.g.has_edge(s.signal_id, fm_id):
                    for ed in store.g[s.signal_id][fm_id].values():
                        if ed.get("rel") == "INDICATES":
                            max_fm_link = max(max_fm_link, float(ed.get("confidence", 0.0)))
            if max_fm_link >= max_link:
                continue
            top_sem = self.matcher.top_fms(f"{s.title} {s.description} {s.category or ''}", k=1)
            if top_sem and top_sem[0][1] >= max_link:
                continue

            we = compute_evidence_weight(s, LinkInfo(confidence=1.0), sim_now, self.rules)
            if we.weight < min_w:
                continue
            ents = {e for e in signal_entities(store, s) if not e.startswith("SIG-")}
            residuals.append((s, we.weight, ents))

        if len(residuals) < min_size:
            self._prev_communities = []
            return []

        # 2. Affinity graph
        aff_g = nx.Graph()
        for s, w_val, ents in residuals:
            aff_g.add_node(s.signal_id, signal=s, weight=w_val, entities=ents)

        # Precompute 1-hop dependency neighborhoods for entities
        ent_nbrs: dict[str, set[str]] = {}
        for _, _, ents in residuals:
            for e in ents:
                if e in ent_nbrs:
                    continue
                nbrs = {e}
                if e in store.g:
                    for _, dst, d in store.g.out_edges(e, data=True):
                        if d.get("rel") in {"DEPENDS_ON", "SUPPORTS"}:
                            nbrs.add(dst)
                    for src_e, _, d in store.g.in_edges(e, data=True):
                        if d.get("rel") in {"DEPENDS_ON", "OPERATES_ON"}:
                            nbrs.add(src_e)
                ent_nbrs[e] = nbrs

        res_texts = [f"{s.title} {s.description}" for s, _, _ in residuals]
        sim_mat = self.matcher.pairwise_similarity_matrix(res_texts)

        for i in range(len(residuals)):
            si, _, ei = residuals[i]
            ei_exp = set().union(*(ent_nbrs.get(e, {e}) for e in ei)) if ei else set()
            for j in range(i + 1, len(residuals)):
                sj, _, ej = residuals[j]
                dt_days = abs((sj.event_time - si.event_time).total_seconds()) / 86400.0
                if dt_days > max_days:
                    continue
                if not (ei_exp & ej):
                    continue
                sim = float(sim_mat[i, j])
                if sim < 0.08:
                    continue
                direct = len(ei & ej) / max(1, len(ei | ej)) if (ei or ej) else 0.0
                ent_overlap = direct if direct > 0.0 else 0.25
                w_edge = 0.40 * ent_overlap + 0.45 * sim + 0.15 * math.exp(-dt_days / 2.0)
                if w_edge >= min_aff:
                    aff_g.add_edge(si.signal_id, sj.signal_id, w=round(w_edge, 4))

        if aff_g.number_of_edges() == 0:
            self._prev_communities = []
            return []

        # 3. Louvain communities (seeded)
        communities = nx.algorithms.community.louvain_communities(
            aff_g, weight="w", seed=seed, resolution=resolution
        )
        # Sort communities deterministically
        sorted_comms = sorted((sorted(c) for c in communities), key=lambda c: (-len(c), c[0]))

        new_prev: list[tuple[str, set[str], int]] = []
        clusters: list[NovelCluster] = []

        for comm in sorted_comms:
            if len(comm) < min_size:
                continue
            comm_sigs = [aff_g.nodes[sid]["signal"] for sid in comm]
            raw_types = {s.source_type for s in comm_sigs if s.source_type not in DERIVED_TYPES}
            comm_types = {
                counted_source_type(s, raw_types)
                for s in comm_sigs
                if s.source_type not in {SourceType.CHANGE, SourceType.BUSINESS_EVENT}
            }
            if len(comm_types) < min_types:
                continue
            span = (max(s.event_time for s in comm_sigs) - min(s.event_time for s in comm_sigs)).total_seconds() / 86400.0
            if span < min_span:
                continue
            mass = sum(float(aff_g.nodes[sid]["weight"]) for sid in comm)
            if mass < min_mass:
                continue
            non_derived = sum(
                1 for s in comm_sigs if s.source_type not in {SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE}
            )
            if non_derived < 2:
                continue

            # Score using feature machinery with bias_novel
            w_items = [
                compute_evidence_weight(s, LinkInfo(confidence=0.85, semantic=0.5), sim_now, self.rules)
                for s in comm_sigs
            ]
            comm_ents: set[str] = set()
            for sid in comm:
                comm_ents.update(aff_g.nodes[sid]["entities"])
            feat = compute_features(
                weighted_items=w_items,
                counter_items=[],
                sim_now=sim_now,
                rules=self.rules,
                scope_entities=comm_ents,
                store=store,
            )
            if feat.features["f_trend"] <= 0.0:
                continue

            sc = score(feat.features, self.rules, bias_override=bias_novel)
            if sc.p_mid < show_thresh:
                continue

            comm_set = set(comm)
            # Match against previous ticks for stability
            matched_id: str | None = None
            streak = 1
            for prev_id, prev_set, prev_streak in self._prev_communities:
                inter = len(comm_set & prev_set)
                union = len(comm_set | prev_set)
                if union > 0 and (inter / union) >= comm_j:
                    matched_id = prev_id
                    streak = prev_streak + 1
                    break

            scope_list = sorted(comm_ents)
            scope_key = "|".join(scope_list[:3]) if scope_list else comm[0]
            if matched_id is None:
                matched_id = "HYP-NOVEL-" + hashlib.sha1(scope_key.encode("utf-8")).hexdigest()[:8]

            new_prev.append((matched_id, comm_set, streak))
            if streak < stable_ticks:
                continue

            # Characterise cluster
            texts = [f"{s.title} {s.description}" for s in comm_sigs]
            # filler words and bare numbers say nothing about a pattern, so they are not offered as its name
            keywords = [w for w in self.matcher.top_terms(texts, k=20) if w.lower() not in _FILLER and not w.isdigit()][:8]
            combined_blob = " ".join(texts)
            top_fm = self.matcher.top_fms(combined_blob, k=1)
            closest_fm = top_fm[0][0] if top_fm else None
            closest_sim = top_fm[0][1] if top_fm else 0.0

            # Suggest RiskTheme via controls/KRIs in scope
            suggested_theme: RiskThemeRef | None = None
            for ent in scope_list:
                if ent not in store.g:
                    continue
                for src_c, _, ed in store.g.in_edges(ent, data=True):
                    if ed.get("rel") in {"OPERATES_ON", "MONITORS"}:
                        for _, target, med in store.g.out_edges(src_c, data=True):
                            if med.get("rel") == "MITIGATES" and store.g.nodes.get(target, {}).get("node_type") == "RiskTheme":
                                tname = str(store.g.nodes[target].get("label", target))
                                suggested_theme = RiskThemeRef(id=target, name=tname)
                                break
                    if suggested_theme is not None:
                        break
                if suggested_theme is not None:
                    break

            ent_str = ", ".join(scope_list[:3]) if scope_list else "multiple entities"
            kw_str = ", ".join(keywords[:4]) if keywords else "correlated anomalies"
            label = f"Unmapped pattern on {ent_str}: {kw_str}"

            snap = HypothesisSnapshot(
                hypothesis_id=matched_id,
                failure_mode_id="NOVEL",
                scope_key=scope_key,
                scope_entities=scope_list,
                tick=sim_now,
                features=sc.features,
                contributions=sc.contributions,
                gates=evaluate_gates(feat, self.rules).as_dict(),
                p_mid=sc.p_mid,
                p_opt=sc.p_mid,
                p_pess=sc.p_mid,
                ci_low=max(0.0, round(sc.p_mid - 0.12, 4)),
                ci_high=min(1.0, round(sc.p_mid + 0.12, 4)),
                state=HypothesisState.NOVEL_CANDIDATE,
                evidence_ids=[s.signal_id for s in comm_sigs],
                config_hash=config_hash,
            )
            meta = NovelPatternMeta(
                keywords=keywords,
                closest_failure_mode=closest_fm,
                closest_similarity=round(closest_sim, 4),
                suggested_theme=suggested_theme,
                suggested_label=label,
            )
            clusters.append(
                NovelCluster(
                    hypothesis_id=matched_id,
                    scope_key=scope_key,
                    scope_entities=scope_list,
                    signals=comm_sigs,
                    snapshot=snap,
                    meta=meta,
                )
            )

        self._prev_communities = new_prev
        return clusters
