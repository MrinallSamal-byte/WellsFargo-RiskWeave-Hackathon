"""DetectionEngine orchestrating per-tick hypothesis scoring, state transitions, and novel discovery (PLAN.md §13.11)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from riskweave.db.repositories import HypothesisRecord, HypothesisRepo, InsightRepo, SignalRepo
from riskweave.detection.evidence import WeightedEvidence, compute_evidence_weight
from riskweave.detection.features import FeatureResult, compute_features
from riskweave.detection.gates import evaluate_gates
from riskweave.detection.hypotheses import build_hypothesis_candidates
from riskweave.detection.novel import NovelCluster, NovelDiscovery
from riskweave.detection.scoring import score
from riskweave.detection.state_machine import StateMachineContext, transition_state
from riskweave.detection.uncertainty import compute_uncertainty
from riskweave.graph.reasoning import counter_signals, is_explained_by
from riskweave.graph.store import GraphStore
from riskweave.models.common import HypothesisState, ensure_utc
from riskweave.models.detection import HypothesisSnapshot, StateTransition, TickResult
from riskweave.models.graph import GraphDelta
from riskweave.models.temporal import DataGap, TemporalResult
from riskweave.semantic.tfidf_matcher import SemanticMatcher
from riskweave.settings import compute_config_hash
from riskweave.temporal.service import TemporalService


@dataclass
class _RuntimeHypState:
    state: HypothesisState = HypothesisState.NONE
    below_downgrade_streak: int = 0
    below_watch_streak: int = 0
    watch_since: datetime | None = None
    became_significant_at: datetime | None = None
    last_snapshot: HypothesisSnapshot | None = None
    last_material_sig_set: set[str] = field(default_factory=set)
    last_material_p: float = 0.0
    dismissed: bool = False
    muted_p_mid: float | None = None
    dismissed_sig_set: set[str] = field(default_factory=set)


class DetectionRepos:
    """Repository bundle for DetectionEngine."""

    def __init__(
        self,
        *,
        signal: SignalRepo,
        hypothesis: HypothesisRepo,
        insight: InsightRepo | None = None,
    ) -> None:
        self.signal = signal
        self.hypothesis = hypothesis
        self.insight = insight


class DetectionEngine:
    """Deterministic per-tick risk detection and novel-pattern discovery engine."""

    def __init__(
        self,
        graph: GraphStore,
        temporal: TemporalService,
        repos: DetectionRepos,
        audit: Any,
        rules: dict[str, Any],
        *,
        matcher: SemanticMatcher | None = None,
        config_dir: str | Path = "code/config",
        config_hash: str | None = None,
    ) -> None:
        self.graph = graph
        self.temporal = temporal
        self.repos = repos
        self.audit = audit
        self.rules = rules
        self.config_dir = Path(config_dir)
        self.config_hash = config_hash or compute_config_hash(self.config_dir)
        self.matcher = matcher
        self.novel_discovery = NovelDiscovery(rules, matcher) if matcher is not None else None
        self._runtime: dict[str, _RuntimeHypState] = {}
        self._novel_cache: dict[str, NovelCluster] = {}

    def reset_state(self) -> None:
        self._runtime.clear()
        self._novel_cache.clear()
        if self.novel_discovery is not None:
            self.novel_discovery.reset()

    def get_novel_meta(self, hypothesis_id: str) -> NovelCluster | None:
        return self._novel_cache.get(hypothesis_id)

    def mark_dismissed(self, hypothesis_id: str, p_mid: float, evidence_ids: list[str]) -> None:
        rt = self._runtime.setdefault(hypothesis_id, _RuntimeHypState())
        rt.dismissed = True
        rt.muted_p_mid = p_mid
        rt.dismissed_sig_set = set(evidence_ids)
        self.repos.hypothesis.set_mute(
            hypothesis_id, {"muted_p_mid": p_mid, "dismissed_sigs": sorted(evidence_ids)}
        )

    def mark_reopened(self, hypothesis_id: str) -> None:
        rt = self._runtime.setdefault(hypothesis_id, _RuntimeHypState())
        rt.dismissed = False
        rt.muted_p_mid = None
        rt.dismissed_sig_set.clear()
        self.repos.hypothesis.set_mute(hypothesis_id, None)

    def _contradictions_for_items(
        self,
        sig_ids: set[str],
        scope_entities: set[str],
    ) -> tuple[int, list[tuple[str, str, str]]]:
        g = self.graph.g
        pairs: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str]] = set()
        for sid in sorted(sig_ids):
            if sid not in g:
                continue
            for src, _, data in g.in_edges(sid, data=True):
                if data.get("rel") == "CONTRADICTS":
                    key = tuple(sorted((src, sid)))
                    if key not in seen:
                        seen.add(key)
                        ev = data.get("evidence", {})
                        detail = str(ev.get("caveat") or ev.get("reason") or "contradicting record")
                        pairs.append((src, sid, detail))
            for _, dst, data in g.out_edges(sid, data=True):
                if data.get("rel") == "CONTRADICTS":
                    key = tuple(sorted((sid, dst)))
                    if key not in seen:
                        seen.add(key)
                        ev = data.get("evidence", {})
                        detail = str(ev.get("caveat") or ev.get("reason") or "contradicting record")
                        pairs.append((sid, dst, detail))
        return len(pairs), pairs

    def _gaps_for_scope(self, scope_entities: set[str], start: datetime, end: datetime, temporal_gaps: list[DataGap]) -> list[DataGap]:
        # Combine gaps reported this tick and historical telemetry gaps over trailing 14d in scope
        found: list[DataGap] = []
        seen: set[tuple[str, str, datetime, datetime]] = set()
        for g in temporal_gaps:
            if g.entity_id in scope_entities:
                k = (g.entity_id, g.metric_id, g.start, g.end)
                if k not in seen:
                    seen.add(k)
                    found.append(g)
        if scope_entities:
            hist_start = end - timedelta(days=14)
            for g in self.temporal.cached_gaps(sorted(scope_entities), hist_start, end):
                k = (g.entity_id, g.metric_id, g.start, g.end)
                if k not in seen:
                    seen.add(k)
                    found.append(g)
        return found

    def run_tick(
        self,
        sim_now: datetime,
        delta: GraphDelta,
        temporal: TemporalResult,
        *,
        late_ids: list[str] | None = None,
    ) -> TickResult:
        """Score all active hypotheses, evaluate gates/states, and run novel discovery (PLAN.md §13.11)."""
        utc_now = ensure_utc(sim_now)
        lookback = int(self.rules.get("windows", {}).get("lookback_days", 21))
        win_start = utc_now - timedelta(days=lookback)
        recent_window_sigs = self.repos.signal.list_window(
            start=win_start, end=utc_now, available_until=utc_now
        )
        existing_hyps = self.repos.hypothesis.list_hypotheses()

        candidates = build_hypothesis_candidates(
            store=self.graph,
            signal_repo=self.repos.signal,
            sim_now=utc_now,
            rules=self.rules,
            existing_hypotheses=existing_hyps,
        )

        snapshots: list[HypothesisSnapshot] = []
        transitions: list[StateTransition] = []
        insights_to_build: list[str] = []
        late_set = set(late_ids or [])

        for cand in candidates:
            existing_rec = self.repos.hypothesis.get_hypothesis(cand.hypothesis_id)
            if existing_rec is None:
                rec = HypothesisRecord(
                    hypothesis_id=cand.hypothesis_id,
                    failure_mode_id=cand.failure_mode_id,
                    scope_key=cand.scope_key,
                    scope_entities=cand.scope_entities,
                    created_tick=utc_now,
                    evolved_from=cand.evolved_from,
                )
                self.repos.hypothesis.upsert_hypothesis(rec)
                self.audit.append(
                    "HYPOTHESIS_CREATED",
                    object_type="hypothesis",
                    object_id=cand.hypothesis_id,
                    payload={"failure_mode_id": cand.failure_mode_id, "scope_key": cand.scope_key},
                    sim_time=utc_now,
                )
            else:
                self.repos.hypothesis.upsert_hypothesis(
                    HypothesisRecord(
                        hypothesis_id=cand.hypothesis_id,
                        failure_mode_id=cand.failure_mode_id,
                        scope_key=cand.scope_key,
                        scope_entities=cand.scope_entities,
                        created_tick=existing_rec.created_tick,
                        evolved_from=existing_rec.evolved_from,
                        muted_until=existing_rec.muted_until,
                    )
                )

            rt = self._runtime.setdefault(cand.hypothesis_id, _RuntimeHypState())
            if existing_rec and existing_rec.muted_until and not rt.dismissed:
                rt.dismissed = True
                rt.muted_p_mid = float(existing_rec.muted_until.get("muted_p_mid", 0.0))
                rt.dismissed_sig_set = set(existing_rec.muted_until.get("dismissed_sigs", []))

            weighted: list[WeightedEvidence] = []
            for sig, link in cand.items:
                _, expl_c, expl_lbl = is_explained_by(self.graph, sig.signal_id)
                weighted.append(
                    compute_evidence_weight(
                        sig,
                        link,
                        utc_now,
                        self.rules,
                        explained_conf=expl_c,
                        explained_by_label=expl_lbl,
                        hypothesis_id=cand.hypothesis_id,
                    )
                )

            scope_set = set(cand.scope_entities)
            counters = counter_signals(
                self.graph,
                self.repos.signal,
                cand.failure_mode_id,
                scope_set,
                win_start,
                utc_now,
                recent_sigs=recent_window_sigs,
            )
            sig_id_set = {it.signal.signal_id for it in weighted}
            n_contra, contra_pairs = self._contradictions_for_items(sig_id_set, scope_set)
            gaps = self._gaps_for_scope(scope_set, win_start, utc_now, temporal.gaps)

            feat = compute_features(
                weighted_items=weighted,
                counter_items=counters,
                sim_now=utc_now,
                rules=self.rules,
                fm_id=cand.failure_mode_id,
                scope_entities=scope_set,
                store=self.graph,
                data_gaps=gaps,
                n_contra_edges=n_contra,
            )
            sc = score(feat.features, self.rules, fm_id=cand.failure_mode_id)
            unc = compute_uncertainty(
                fm_id=cand.failure_mode_id,
                scope_entities=scope_set,
                weighted_items=weighted,
                counter_items=counters,
                base_features=feat,
                p_mid=sc.p_mid,
                sim_now=utc_now,
                rules=self.rules,
                data_gaps=gaps,
                contradiction_pairs=contra_pairs,
            )
            gates = evaluate_gates(feat, self.rules)

            new_since_dismiss = len(sig_id_set - rt.dismissed_sig_set) if rt.dismissed else 0
            sm_out = transition_state(
                StateMachineContext(
                    current_state=rt.state,
                    p_mid=sc.p_mid,
                    p_opt=unc.p_opt,
                    p_pess=unc.p_pess,
                    gates=gates,
                    n_items_w01=feat.n_items_w01,
                    n_types=feat.n_types,
                    n_contra=feat.n_contra,
                    below_downgrade_streak=rt.below_downgrade_streak,
                    below_watch_streak=rt.below_watch_streak,
                    dismissed=rt.dismissed,
                    muted_p_mid=rt.muted_p_mid,
                    new_evidence_since_dismiss=new_since_dismiss,
                    ambiguous_gap_ok=bool(gaps and feat.features.get("f_quality", 1.0) < 0.92),
                    total_items=len(weighted),
                    emerging_momentum_ok=(
                        feat.features.get("f_trend", 0.0) > 0.0
                        or feat.features.get("f_acc", 0.0) >= 0.65
                        or feat.features.get("f_impact", 0.0) >= 0.40
                    ),
                ),
                self.rules,
            )

            prev_state = rt.state
            rt.state = sm_out.next_state
            rt.below_downgrade_streak = sm_out.below_downgrade_streak
            rt.below_watch_streak = sm_out.below_watch_streak
            if sm_out.unmuted_reraise:
                rt.dismissed = False
                rt.muted_p_mid = None
                self.repos.hypothesis.set_mute(cand.hypothesis_id, None)

            if rt.state == HypothesisState.WATCH and rt.watch_since is None:
                rt.watch_since = utc_now
            if rt.state in {HypothesisState.EMERGING, HypothesisState.NEEDS_INVESTIGATION}:
                if rt.watch_since is None:
                    rt.watch_since = utc_now
                if rt.became_significant_at is None:
                    rt.became_significant_at = utc_now

            recomputed_late = sorted(sig_id_set & late_set)
            snap = HypothesisSnapshot(
                hypothesis_id=cand.hypothesis_id,
                failure_mode_id=cand.failure_mode_id,
                scope_key=cand.scope_key,
                scope_entities=cand.scope_entities,
                tick=utc_now,
                features=sc.features,
                contributions=sc.contributions,
                gates=gates.as_dict(),
                gate_reasons=gates.reasons,
                p_mid=sc.p_mid,
                p_opt=unc.p_opt,
                p_pess=unc.p_pess,
                ci_low=unc.ci_low,
                ci_high=unc.ci_high,
                state=rt.state,
                evidence_ids=sorted(sig_id_set),
                uncertainty_reasons=unc.reasons,
                open_questions=unc.open_questions,
                recomputed_due_to_late=recomputed_late,
                config_hash=self.config_hash,
            )
            self.repos.hypothesis.save_snapshot(snap)
            snapshots.append(snap)
            rt.last_snapshot = snap

            if abs(sc.p_mid - rt.last_material_p) >= 0.02 or rt.state != prev_state:
                self.audit.append(
                    "SCORE_COMPUTED",
                    object_type="hypothesis",
                    object_id=cand.hypothesis_id,
                    payload={"p_mid": sc.p_mid, "p_opt": unc.p_opt, "p_pess": unc.p_pess, "state": str(rt.state)},
                    sim_time=utc_now,
                )

            if rt.state != prev_state or sm_out.unmuted_reraise:
                tr = StateTransition(
                    hypothesis_id=cand.hypothesis_id,
                    failure_mode_id=cand.failure_mode_id,
                    from_state=prev_state,
                    to_state=rt.state,
                    tick=utc_now,
                    p_mid=sc.p_mid,
                    p_opt=unc.p_opt,
                    p_pess=unc.p_pess,
                    gates=gates.as_dict(),
                    reasons=sm_out.reasons,
                )
                transitions.append(tr)
                self.audit.append(
                    "STATE_TRANSITION",
                    object_type="hypothesis",
                    object_id=cand.hypothesis_id,
                    payload=tr.model_dump(mode="json"),
                    sim_time=utc_now,
                )

            # Build or refresh Insight when active (>= WATCH) and material change occurred
            if rt.state in {
                HypothesisState.WATCH,
                HypothesisState.EMERGING,
                HypothesisState.NEEDS_INVESTIGATION,
                HypothesisState.RESOLVING,
            }:
                material = (
                    rt.state != prev_state
                    or abs(sc.p_mid - rt.last_material_p) >= 0.05
                    or len(sig_id_set - rt.last_material_sig_set) >= 1
                    or sm_out.unmuted_reraise
                    or bool(recomputed_late)
                )
                if material:
                    insights_to_build.append(cand.hypothesis_id)
                    rt.last_material_p = sc.p_mid
                    rt.last_material_sig_set = set(sig_id_set)

        # Novel pattern discovery (EO-4)
        novel_ids: list[str] = []
        if self.novel_discovery is not None:
            clusters = self.novel_discovery.discover(
                store=self.graph,
                signal_repo=self.repos.signal,
                sim_now=utc_now,
                config_hash=self.config_hash,
            )
            for cl in clusters:
                self._novel_cache[cl.hypothesis_id] = cl
                existing_n = self.repos.hypothesis.get_hypothesis(cl.hypothesis_id)
                if existing_n is None:
                    self.repos.hypothesis.upsert_hypothesis(
                        HypothesisRecord(
                            hypothesis_id=cl.hypothesis_id,
                            failure_mode_id="NOVEL",
                            scope_key=cl.scope_key,
                            scope_entities=cl.scope_entities,
                            created_tick=utc_now,
                        )
                    )
                    transitions.append(
                        StateTransition(
                            hypothesis_id=cl.hypothesis_id,
                            failure_mode_id="NOVEL",
                            from_state=HypothesisState.NONE,
                            to_state=HypothesisState.NOVEL_CANDIDATE,
                            tick=utc_now,
                            p_mid=cl.snapshot.p_mid,
                            p_opt=cl.snapshot.p_opt,
                            p_pess=cl.snapshot.p_pess,
                            gates=cl.snapshot.gates,
                            reasons=[cl.meta.suggested_label],
                        )
                    )
                self.repos.hypothesis.save_snapshot(cl.snapshot)
                snapshots.append(cl.snapshot)
                insights_to_build.append(cl.hypothesis_id)
                novel_ids.append(cl.hypothesis_id)

        return TickResult(
            snapshots=snapshots,
            transitions=transitions,
            insights_to_build=list(dict.fromkeys(insights_to_build)),
            novel_candidates=novel_ids,
        )

    def rescore_hypothesis_now(self, hypothesis_id: str, sim_now: datetime) -> HypothesisSnapshot | None:
        """Immediately recompute score and bounds for a hypothesis (e.g. after CHALLENGE_EVIDENCE)."""
        hyp = self.repos.hypothesis.get_hypothesis(hypothesis_id)
        if hyp is None:
            return None
        utc_now = ensure_utc(sim_now)
        lookback = int(self.rules.get("windows", {}).get("lookback_days", 21))
        min_link = float(self.rules.get("links", {}).get("min_support_link", 0.30))
        win_start = utc_now - timedelta(days=lookback)
        is_novel = hyp.failure_mode_id == "NOVEL"

        if is_novel:
            from riskweave.models.graph import LinkInfo

            hist = self.repos.hypothesis.history(hypothesis_id)
            ev_ids = hist[-1].evidence_ids if hist else []
            sigs_map = self.repos.signal.get_many(ev_ids)
            items = [
                (
                    sigs_map[sid],
                    LinkInfo(
                        confidence=0.85,
                        semantic=0.5,
                        disputed=self.graph.is_signal_disputed(sid),
                    ),
                )
                for sid in ev_ids
                if sid in sigs_map and not sigs_map[sid].retracted
            ]
        else:
            items = self._support_for_hyp(hyp, win_start, utc_now, min_link)

        weighted: list[WeightedEvidence] = []
        for sig, link in items:
            if not link.disputed and self.graph.is_signal_disputed(sig.signal_id):
                link = link.model_copy(update={"disputed": True})
            _, expl_c, expl_lbl = is_explained_by(self.graph, sig.signal_id)
            weighted.append(
                compute_evidence_weight(
                    sig, link, utc_now, self.rules, explained_conf=expl_c, explained_by_label=expl_lbl, hypothesis_id=hypothesis_id
                )
            )
        scope_set = set(hyp.scope_entities)
        counters = (
            []
            if is_novel
            else counter_signals(self.graph, self.repos.signal, hyp.failure_mode_id, scope_set, win_start, utc_now)
        )
        sig_id_set = {it.signal.signal_id for it in weighted}
        n_contra, contra_pairs = self._contradictions_for_items(sig_id_set, scope_set)
        gaps = self._gaps_for_scope(scope_set, win_start, utc_now, [])

        feat = compute_features(
            weighted_items=weighted,
            counter_items=counters,
            sim_now=utc_now,
            rules=self.rules,
            fm_id=None if is_novel else hyp.failure_mode_id,
            scope_entities=scope_set,
            store=self.graph,
            data_gaps=gaps,
            n_contra_edges=n_contra,
        )
        bias_override = float(self.rules.get("novel", {}).get("bias", -3.5)) if is_novel else None
        sc = score(feat.features, self.rules, fm_id=None if is_novel else hyp.failure_mode_id, bias_override=bias_override)
        if is_novel:
            from riskweave.models.detection import UncertaintyResult

            unc = UncertaintyResult(
                p_opt=sc.p_mid,
                p_pess=sc.p_mid,
                ci_low=max(0.0, round(sc.p_mid - 0.12, 4)),
                ci_high=min(1.0, round(sc.p_mid + 0.12, 4)),
                n_eff=round(sum(it.weight for it in weighted), 4),
            )
        else:
            unc = compute_uncertainty(
                fm_id=hyp.failure_mode_id,
                scope_entities=scope_set,
                weighted_items=weighted,
                counter_items=counters,
                base_features=feat,
                p_mid=sc.p_mid,
                sim_now=utc_now,
                rules=self.rules,
                data_gaps=gaps,
                contradiction_pairs=contra_pairs,
            )
        gates = evaluate_gates(feat, self.rules)
        rt = self._runtime.setdefault(hypothesis_id, _RuntimeHypState())
        if is_novel:
            next_state = HypothesisState.NOVEL_CANDIDATE if sc.p_mid >= float(self.rules.get("novel", {}).get("show_threshold", 0.60)) else HypothesisState.NONE
        else:
            sm_out = transition_state(
                StateMachineContext(
                    current_state=rt.state,
                    p_mid=sc.p_mid,
                    p_opt=unc.p_opt,
                    p_pess=unc.p_pess,
                    gates=gates,
                    n_items_w01=feat.n_items_w01,
                    n_types=feat.n_types,
                    n_contra=feat.n_contra,
                    below_downgrade_streak=rt.below_downgrade_streak,
                    below_watch_streak=rt.below_watch_streak,
                ),
                self.rules,
            )
            next_state = sm_out.next_state
        rt.state = next_state
        snap = HypothesisSnapshot(
            hypothesis_id=hypothesis_id,
            failure_mode_id=hyp.failure_mode_id,
            scope_key=hyp.scope_key,
            scope_entities=hyp.scope_entities,
            tick=utc_now,
            features=sc.features,
            contributions=sc.contributions,
            gates=gates.as_dict(),
            gate_reasons=gates.reasons,
            p_mid=sc.p_mid,
            p_opt=unc.p_opt,
            p_pess=unc.p_pess,
            ci_low=unc.ci_low,
            ci_high=unc.ci_high,
            state=rt.state,
            evidence_ids=sorted(sig_id_set),
            uncertainty_reasons=unc.reasons,
            open_questions=unc.open_questions,
            config_hash=self.config_hash,
        )
        self.repos.hypothesis.save_snapshot(snap)
        return snap

    def _support_for_hyp(self, hyp: HypothesisRecord, start: datetime, end: datetime, min_link: float):
        from riskweave.graph.reasoning import signal_entities, supporting_signals

        all_fm = supporting_signals(self.graph, self.repos.signal, hyp.failure_mode_id, start, end, min_link=min_link)
        scope = set(hyp.scope_entities)
        if not scope:
            return all_fm
        return [(s, li) for s, li in all_fm if (signal_entities(self.graph, s) & scope)]
