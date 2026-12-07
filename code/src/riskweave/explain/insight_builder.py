"""InsightBuilder assembling complete §15.1 Insight objects and versioning on material changes (AGENTS.md §5)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from riskweave import __version__
from riskweave.db.repositories import HypothesisRepo, InsightRepo, ReferenceRepo, SignalRepo
from riskweave.detection.control_advisor import recommend_controls_for_insight
from riskweave.detection.engine import DetectionEngine
from riskweave.detection.evidence import compute_evidence_weight
from riskweave.detection.features import compute_features
from riskweave.detection.forecast import forecast_trajectory
from riskweave.detection.scenario_match import load_scenario_library, match_scenario_signature
from riskweave.explain.narrative_template import render as render_template
from riskweave.explain.sensitivity import compute_loo_sensitivity
from riskweave.graph.impact import insight_exposure
from riskweave.graph.paths import best_paths
from riskweave.graph.reasoning import counter_signals, is_explained_by, link_info
from riskweave.graph.store import GraphStore
from riskweave.models.common import (
    EntityType,
    HypothesisState,
    InsightKind,
    ReviewStatus,
    SourceType,
    ensure_utc,
)
from riskweave.models.graph import LinkInfo
from riskweave.models.insight import (
    AffectedEntity,
    ConfidenceSummary,
    CounterEvidenceItem,
    EvidenceItemLink,
    FailureModeRef,
    GraphPathSummary,
    Insight,
    InsightEvidenceItem,
    InsightTiming,
    NarrativePayload,
    RelatedFailureMode,
    RiskThemeRef,
    TemporalPatternItem,
)
from riskweave.temporal.leadlag import lead_lag
from riskweave.temporal.service import TemporalService


def _confidence_label(p: float) -> str:
    if p >= 0.75:
        return "High"
    if p >= 0.50:
        return "Moderate"
    if p >= 0.30:
        return "Low"
    return "Minimal"


class InsightRepos:
    def __init__(
        self,
        *,
        signal: SignalRepo,
        hypothesis: HypothesisRepo,
        insight: InsightRepo,
        reference: ReferenceRepo,
    ) -> None:
        self.signal = signal
        self.hypothesis = hypothesis
        self.insight = insight
        self.reference = reference


class InsightBuilder:
    """Builds and persists versioned §15.1 Insight objects from detection snapshots."""

    def __init__(
        self,
        graph: GraphStore,
        temporal: TemporalService,
        repos: InsightRepos,
        audit: Any,
        rules: dict[str, Any],
        *,
        config_dir: str | Path = "code/config",
        engine: DetectionEngine | None = None,
    ) -> None:
        self.graph = graph
        self.temporal = temporal
        self.repos = repos
        self.audit = audit
        self.rules = rules
        self.config_dir = Path(config_dir)
        self.engine = engine
        self.scenario_library = load_scenario_library(self.config_dir)

    def build(self, hypothesis_id: str, sim_now: datetime, *, force_new_version: bool = False) -> Insight | None:
        """Build or version-update the Insight for hypothesis_id at sim_now."""
        utc_now = ensure_utc(sim_now)
        hyp = self.repos.hypothesis.get_hypothesis(hypothesis_id)
        if hyp is None:
            return None
        hist = self.repos.hypothesis.history(hypothesis_id)
        if not hist:
            return None
        snap = hist[-1]

        prev_ins = self.repos.insight.get_by_hypothesis(hypothesis_id)
        if prev_ins is not None and not force_new_version:
            same_state = prev_ins.state == snap.state
            same_evs = {e.signal_id for e in prev_ins.evidence} == set(snap.evidence_ids)
            small_p_diff = abs(prev_ins.confidence.p_mid - snap.p_mid) < 0.03
            same_unc = {u.code for u in prev_ins.uncertainty_reasons} == {u.code for u in snap.uncertainty_reasons}
            if same_state and same_evs and small_p_diff and same_unc and not snap.recomputed_due_to_late:
                return prev_ins

        is_novel = hyp.failure_mode_id == "NOVEL"
        kind = InsightKind.NOVEL_PATTERN if is_novel else InsightKind.KNOWN_FAILURE_MODE

        sigs_map = self.repos.signal.get_many(snap.evidence_ids)
        sigs = [sigs_map[sid] for sid in snap.evidence_ids if sid in sigs_map]
        sigs.sort(key=lambda s: (s.event_time, s.signal_id))
        if not sigs:
            return None

        # Compute per-signal weights
        weighted = []
        for s in sigs:
            is_disp = self.graph.is_signal_disputed(s.signal_id)
            if is_novel:
                li = LinkInfo(confidence=0.85, semantic=0.5, disputed=is_disp)
            else:
                base_li = link_info(self.graph, s.signal_id, hyp.failure_mode_id) or LinkInfo(confidence=0.5)
                li = base_li if (not is_disp or base_li.disputed) else base_li.model_copy(update={"disputed": True})
            _, expl_c, expl_lbl = is_explained_by(self.graph, s.signal_id)
            weighted.append(
                compute_evidence_weight(
                    s,
                    li,
                    utc_now,
                    self.rules,
                    explained_conf=expl_c,
                    explained_by_label=expl_lbl,
                    hypothesis_id=hypothesis_id,
                )
            )

        total_w = sum(w.weight for w in weighted) or 1.0
        # Compute feature breakdown + temporal stats
        scope_set = set(hyp.scope_entities)
        lookback = int(self.rules.get("windows", {}).get("lookback_days", 21))
        win_start = utc_now - timedelta(days=lookback)
        counters = (
            []
            if is_novel
            else counter_signals(self.graph, self.repos.signal, hyp.failure_mode_id, scope_set, win_start, utc_now)
        )
        feat = compute_features(
            weighted_items=weighted,
            counter_items=counters,
            sim_now=utc_now,
            rules=self.rules,
            fm_id=None if is_novel else hyp.failure_mode_id,
            scope_entities=scope_set,
            store=self.graph,
        )

        # Evidence table sorted by weight desc
        evidence_items: list[InsightEvidenceItem] = []
        for w in sorted(weighted, key=lambda x: (-x.weight, x.signal.signal_id)):
            evidence_items.append(
                InsightEvidenceItem(
                    signal_id=w.signal.signal_id,
                    source_type=w.signal.source_type,
                    source_record_id=w.signal.source_record_id,
                    title=w.signal.title,
                    event_time=w.signal.event_time,
                    available_at=w.signal.available_at,
                    weight=round(w.weight, 4),
                    share=round(w.weight / total_w, 4),
                    loo_delta_p=None,
                    link=EvidenceItemLink(
                        confidence=w.link.confidence,
                        explicit=w.link.explicit,
                        semantic=w.link.semantic,
                        graph=w.link.graph,
                        path=w.link.path,
                        matched_terms=w.link.matched_terms,
                    ),
                    flags=list(w.signal.flags),
                    disputed=w.link.disputed,
                    severity=w.signal.severity,
                )
            )

        # Affected entities weighted by evidence involvement
        ent_weights: dict[str, float] = {}
        for w in weighted:
            for rtype, vals in w.signal.entity_refs.items():
                if rtype in {"change", "metric"}:
                    continue
                for eid in vals:
                    ent_weights[eid] = ent_weights.get(eid, 0.0) + w.weight
        for eid in hyp.scope_entities:
            ent_weights.setdefault(eid, 0.05)

        affected_entities: list[AffectedEntity] = []
        for eid, ew in sorted(ent_weights.items(), key=lambda x: (-x[1], x[0])):
            ndata = self.graph.get(eid) or {}
            etype = str(ndata.get("node_type", "Entity"))
            ename = str(ndata.get("label", eid))
            role = "weakened_control" if etype == "Control" else "affected"
            affected_entities.append(
                AffectedEntity(id=eid, type=etype, name=ename, role=role, weight=round(ew / total_w, 4))
            )

        # FailureMode & RiskTheme metadata
        fm_ref: FailureModeRef | None = None
        if not is_novel:
            fm_ent = self.repos.reference.get(hyp.failure_mode_id)
            fm_name = fm_ent.name if fm_ent else hyp.failure_mode_id
            theme_ref: RiskThemeRef | None = None
            if fm_ent and fm_ent.attributes.get("theme_id"):
                tid = str(fm_ent.attributes["theme_id"])
                t_ent = self.repos.reference.get(tid)
                theme_ref = RiskThemeRef(id=tid, name=t_ent.name if t_ent else tid)
            fm_ref = FailureModeRef(id=hyp.failure_mode_id, name=fm_name, risk_theme=theme_ref)

        # Related competing failure modes (§13.9)
        related_fms: list[RelatedFailureMode] = []
        if not is_novel:
            min_share = float(self.rules.get("thresholds", {}).get("related_fm_min_share", 0.40))
            min_p = float(self.rules.get("thresholds", {}).get("related_fm_min_p", 0.30))
            for other_snap in self.repos.hypothesis.latest_snapshots():
                if other_snap.failure_mode_id in {hyp.failure_mode_id, "NOVEL"}:
                    continue
                if other_snap.p_mid < min_p:
                    continue
                shared = set(snap.evidence_ids) & set(other_snap.evidence_ids)
                if not shared:
                    continue
                shared_w = sum(w.weight for w in weighted if w.signal.signal_id in shared)
                ratio = shared_w / total_w
                if ratio >= min_share:
                    o_ent = self.repos.reference.get(other_snap.failure_mode_id)
                    related_fms.append(
                        RelatedFailureMode(
                            id=other_snap.failure_mode_id,
                            name=o_ent.name if o_ent else other_snap.failure_mode_id,
                            p=other_snap.p_mid,
                            shared_evidence_ratio=round(ratio, 4),
                        )
                    )

        # Timing (preserving earliest watch / became_significant_at matching target significance)
        first_sig_at = min(s.event_time for s in sigs)
        watch_since = next((s.tick for s in hist if s.state != HypothesisState.NONE), None)
        first_em = next((s.tick for s in hist if s.state == HypothesisState.EMERGING), None)
        first_novel = next((s.tick for s in hist if s.state == HypothesisState.NOVEL_CANDIDATE), None)
        if is_novel or snap.state == HypothesisState.NOVEL_CANDIDATE:
            became_sig_at = first_novel
        elif first_em is not None:
            became_sig_at = first_em
        else:
            became_sig_at = next((s.tick for s in hist if s.state == HypothesisState.NEEDS_INVESTIGATION), None)

        # Temporal patterns derived purely from features/stats/signals
        temporal_patterns = self._build_temporal_patterns(weighted, feat, sigs, utc_now)

        # Graph paths (top-k)
        graph_paths: list[GraphPathSummary] = []
        if not is_novel:
            top_sources = [ev.signal_id for ev in evidence_items[:6]]
            raw_paths = best_paths(self.graph.g, top_sources, hyp.failure_mode_id, k=4)
            graph_paths = [GraphPathSummary.model_validate(p) for p in raw_paths]

        # Counter-evidence items
        counter_items = [
            CounterEvidenceItem(
                signal_id=c.signal_id,
                reason=c.reason,
                weight=round(c.weight, 4),
                counter_type=c.counter_type,
            )
            for c in counters
        ]

        # Recommended investigation steps
        inv_steps: list[str] = []
        for q in snap.open_questions[:4]:
            inv_steps.append(q)
        if not inv_steps and affected_entities:
            inv_steps.append(f"Review recent changes, open issues, and control coverage for {affected_entities[0].id}.")

        # Novel metadata if applicable
        novel_meta = None
        if is_novel and self.engine is not None:
            cl = self.engine.get_novel_meta(hypothesis_id)
            if cl is not None:
                novel_meta = cl.meta

        # Scenario match (explanatory only)
        scn_match = match_scenario_signature(sigs, self.scenario_library)

        # Preserve prior version, insight_id, and review_status
        insight_id = (
            prev_ins.insight_id
            if prev_ins is not None
            else "INS-" + hashlib.sha1(hypothesis_id.encode("utf-8")).hexdigest()[:8]
        )
        review_status = prev_ins.review_status if prev_ins is not None else ReviewStatus.UNREVIEWED
        version = (prev_ins.version + 1) if prev_ins is not None else 1

        # Title
        top_ent_lbl = affected_entities[0].id if affected_entities else "scoped entities"
        if is_novel:
            title = novel_meta.suggested_label if novel_meta else f"Unmapped pattern on {top_ent_lbl}"
        elif snap.state == HypothesisState.NEEDS_INVESTIGATION:
            title = f"Needs investigation: {fm_ref.name if fm_ref else hyp.failure_mode_id} on {top_ent_lbl}"
        elif snap.state == HypothesisState.WATCH:
            title = f"Watch: early signals for {fm_ref.name if fm_ref else hyp.failure_mode_id} on {top_ent_lbl}"
        else:
            title = f"Emerging risk: {fm_ref.name if fm_ref else hyp.failure_mode_id} on {top_ent_lbl}"

        feat_cfg = self.rules.get("features", {})
        exposure_payload = (
            insight_exposure(self.graph.g, [e.id for e in affected_entities], rules=self.rules)
            if feat_cfg.get("rw_01")
            else None
        )
        trajectory_payload = forecast_trajectory(hist, self.rules) if feat_cfg.get("rw_02") else None

        ins = Insight(
            insight_id=insight_id,
            version=version,
            hypothesis_id=hypothesis_id,
            kind=kind,
            state=snap.state,
            review_status=review_status,
            title=title,
            failure_mode=fm_ref,
            related_failure_modes=related_fms,
            affected_entities=affected_entities,
            confidence=ConfidenceSummary(
                p_mid=round(snap.p_mid, 4),
                p_opt=round(snap.p_opt, 4),
                p_pess=round(snap.p_pess, 4),
                interval_80=[round(snap.ci_low, 4), round(snap.ci_high, 4)],
                label=_confidence_label(snap.p_mid),
            ),
            timing=InsightTiming(
                first_signal_at=first_sig_at,
                watch_since=watch_since,
                became_significant_at=became_sig_at,
                as_of=utc_now,
            ),
            temporal_patterns=temporal_patterns,
            feature_contributions=snap.contributions,
            gates=snap.gates,
            evidence=evidence_items,
            counter_evidence=counter_items,
            uncertainty_reasons=snap.uncertainty_reasons,
            open_questions=snap.open_questions,
            recommended_investigation_steps=inv_steps,
            graph_paths=graph_paths,
            scenario_match=scn_match,
            narrative=NarrativePayload(text="", source="template", validated=True),
            novel_meta=novel_meta,
            config_hash=snap.config_hash,
            engine_version=__version__,
            exposure=exposure_payload,
            trajectory=trajectory_payload,
        )

        if feat_cfg.get("rw_03"):
            ins.control_recommendations = recommend_controls_for_insight(
                ins,
                self.graph,
                self.repos.signal,
                sim_now=utc_now,
                rules=self.rules,
            )

        # Populate LOO delta on top evidence items
        sens = compute_loo_sensitivity(
            insight=ins,
            signal_repo=self.repos.signal,
            graph=self.graph,
            rules=self.rules,
            precomputed_weighted=weighted,
            precomputed_counters=counters,
        )
        delta_map = {item.key: item.delta_p for item in sens.by_evidence}
        for ev in ins.evidence:
            if ev.signal_id in delta_map:
                ev.loo_delta_p = delta_map[ev.signal_id]

        ins.narrative = render_template(ins)
        self.repos.insight.save_version(ins, tick=utc_now)
        self.audit.append(
            "INSIGHT_VERSION_CREATED",
            object_type="insight",
            object_id=ins.insight_id,
            payload={"version": ins.version, "state": str(ins.state), "p_mid": ins.confidence.p_mid},
            sim_time=utc_now,
        )
        return ins

    def _build_temporal_patterns(self, weighted, feat, sigs, sim_now: datetime) -> list[TemporalPatternItem]:
        patterns: list[TemporalPatternItem] = []
        top_cites = [w.signal.signal_id for w in sorted(weighted, key=lambda x: (-x.weight, x.signal.signal_id))[:3]]

        if feat.rate_ratio > 1.3 and feat.rate_ratio_p < 0.10:
            patterns.append(
                TemporalPatternItem(
                    type="ACCELERATION",
                    text=f"Signal rate increased {feat.rate_ratio:.1f}x in the last 7 days vs prior 14 days (p={feat.rate_ratio_p:.4f})",
                    evidence=top_cites,
                )
            )
        if feat.recurrences > 0:
            ep_cites = [s.signal_id for s in sigs if s.metrics.get("recurrence", 0.0) > 0] or top_cites
            patterns.append(
                TemporalPatternItem(
                    type="RECURRENCE",
                    text=f"Anomaly episode recurred {feat.recurrences} time(s) after a temporary recovery period",
                    evidence=ep_cites[:3],
                )
            )
        if feat.active_days_14 >= 3:
            patterns.append(
                TemporalPatternItem(
                    type="PERSISTENCE",
                    text=f"Related evidence persisted across {feat.active_days_14} active days over the trailing 14-day window",
                    evidence=top_cites,
                )
            )
        if feat.severity_tau > 0.15 and feat.severity_p < 0.20:
            patterns.append(
                TemporalPatternItem(
                    type="SEVERITY_ESCALATION",
                    text=f"Signal severity escalated monotonically over time (Kendall tau={feat.severity_tau:.2f})",
                    evidence=top_cites,
                )
            )
        if feat.features.get("f_ctrl", 0.0) >= 0.40:
            ctrl_cites = [
                s.signal_id for s in sigs if s.source_type in {SourceType.CONTROL_TEST, SourceType.ISSUE}
            ] or top_cites
            patterns.append(
                TemporalPatternItem(
                    type="CONTROL_WEAKNESS",
                    text=f"Mitigating controls show weakness or exception pressure (f_ctrl={feat.features['f_ctrl']:.2f})",
                    evidence=ctrl_cites[:3],
                )
            )

        # Optional lead-lag across active episodes/series
        episodes = [s for s in sigs if s.source_type == SourceType.ANOMALY_EPISODE]
        bursts = [s for s in sigs if s.source_type == SourceType.BURST_EPISODE]
        if episodes and bursts:
            ep = episodes[0]
            bp = bursts[0]
            lag_d = round((bp.event_time - ep.event_time).total_seconds() / 86400.0, 1)
            if 0.5 <= lag_d <= 7.0:
                patterns.append(
                    TemporalPatternItem(
                        type="LEAD_LAG",
                        text=f"{ep.category or 'Anomaly'} preceded {bp.category or 'volume burst'} by ~{lag_d} days",
                        evidence=[ep.signal_id, bp.signal_id],
                    )
                )

        return patterns
