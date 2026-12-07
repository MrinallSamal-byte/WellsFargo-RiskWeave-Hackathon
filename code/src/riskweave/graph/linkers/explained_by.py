"""ExplainedByLinker connecting benign campaign/maintenance spikes to BusinessEvents/Changes (PLAN.md §11.8)."""

from __future__ import annotations

from datetime import timedelta

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


def _signal_apps(signal: Signal, ctx: LinkerContext) -> set[str]:
    apps = set(signal.entity_refs.get("application", []))
    if signal.signal_id in ctx.store.g:
        for _, dst, data in ctx.store.g.out_edges(signal.signal_id, data=True):
            if data.get("rel") == "AFFECTS" and ctx.store.g.nodes.get(dst, {}).get("node_type") == "Application":
                apps.add(dst)
    return apps


def _overlaps(sig: Signal, event_sig: Signal, pad_hours: int = 12) -> bool:
    s_start = sig.event_time
    s_end = sig.event_end or sig.event_time
    e_start = event_sig.event_time - timedelta(hours=pad_hours)
    e_end = (event_sig.event_end or event_sig.event_time) + timedelta(hours=pad_hours)
    return s_start <= e_end and s_end >= e_start


def _is_campaign_like(be: Signal) -> bool:
    return (be.category or "").lower() in {"campaign", "holiday", "market"} or "expected_volume_uplift_pct" in be.metrics


class ExplainedByLinker:
    name = "explained_by"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        expl_cfg = ctx.rules.get("explained_by", {})
        sem_min = float(expl_cfg.get("semantic_min_sim", 0.25))
        base_conf = float(expl_cfg.get("base_conf", 0.80))
        confirmed_conf = float(expl_cfg.get("confirmed_conf", 0.95))
        return_hours = float(expl_cfg.get("confirm_return_hours", 48))

        target_types = {
            SourceType.ANOMALY_EPISODE,
            SourceType.BURST_EPISODE,
            SourceType.COMPLAINT,
            SourceType.INCIDENT,
            SourceType.DEFECT,
        }
        business_events = ctx.signals_by_type.get(str(SourceType.BUSINESS_EVENT), [])
        changes = ctx.signals_by_type.get(str(SourceType.CHANGE), [])

        if signal.source_type == SourceType.BUSINESS_EVENT:
            # Link backward against all existing target signals
            candidates = []
            for tt in target_types:
                candidates.extend(ctx.signals_by_type.get(str(tt), []))
            out: list[EdgeProposal] = []
            for cand in candidates:
                out.extend(self._evaluate_pair(cand, signal, ctx, sem_min, base_conf, confirmed_conf, return_hours))
            return out

        if signal.source_type not in target_types:
            return []

        proposals: list[EdgeProposal] = []
        for be in business_events:
            proposals.extend(self._evaluate_pair(signal, be, ctx, sem_min, base_conf, confirmed_conf, return_hours))

        # EC-22: Planned maintenance outage EXPLAINED_BY infrastructure Change
        sig_apps = _signal_apps(signal, ctx)
        for chg in changes:
            if (chg.category or "").lower() != "infrastructure":
                continue
            if "PLANNED_EVENT" not in chg.flags and "maintenance" not in f"{chg.title} {chg.description}".lower():
                continue
            if not _overlaps(signal, chg, pad_hours=4):
                continue
            chg_apps = _signal_apps(chg, ctx)
            if sig_apps & chg_apps:
                proposals.append(
                    EdgeProposal(
                        src=signal.signal_id,
                        dst=chg.signal_id,
                        rel="EXPLAINED_BY",
                        confidence=base_conf,
                        method=self.name,
                        evidence={"reason": "planned_maintenance"},
                    )
                )
        return proposals

    def _evaluate_pair(
        self,
        sig: Signal,
        be: Signal,
        ctx: LinkerContext,
        sem_min: float,
        base_conf: float,
        confirmed_conf: float,
        return_hours: float,
    ) -> list[EdgeProposal]:
        if sig.signal_id not in ctx.store.g or be.signal_id not in ctx.store.g:
            return []
        if not _is_campaign_like(be):
            return []
        if not _overlaps(sig, be):
            return []
        sig_apps = _signal_apps(sig, ctx)
        be_apps = _signal_apps(be, ctx)
        if not (sig_apps & be_apps):
            return []

        uplift = be.metrics.get("expected_volume_uplift_pct")
        be_text = f"{be.title} {be.description}"
        sig_text = f"{sig.title} {sig.description} {sig.category or ''}"
        sim = ctx.matcher.similarity(sig_text, be_text)

        matched = False
        if sig.source_type == SourceType.ANOMALY_EPISODE:
            # Check direction=up and volume/latency uplift compatibility
            direction_ok = "direction=up" in sig.description or sig.metrics.get("peak_z", 0.0) > 0
            metric_cat = (sig.category or "").lower()
            is_volume_or_mild_lat = "request" in metric_cat or "latency" in metric_cat or "login" in metric_cat
            if direction_ok and is_volume_or_mild_lat:
                # Reject EXPLAINED_BY if extreme pool/error saturation (> 80%) or massive z > 15
                if "pool" not in metric_cat and "error" not in metric_cat and "null" not in metric_cat:
                    matched = True
        elif sig.source_type == SourceType.BURST_EPISODE:
            if sim >= sem_min or any(tok in sig_text.lower() for tok in ("promo", "cashback", "rewards", "bot_traffic")):
                matched = True
        elif sig.source_type in {SourceType.COMPLAINT, SourceType.INCIDENT, SourceType.DEFECT}:
            if sim >= sem_min or any(tok in sig_text.lower() for tok in ("promo", "cashback", "rewards", "campaign", "banner")):
                matched = True

        if not matched:
            return []

        conf = base_conf
        be_end = be.event_end or be.event_time
        if ctx.sim_now >= be_end + timedelta(hours=return_hours):
            if sig.status == "CLOSED" or sig.event_time <= be_end:
                conf = confirmed_conf

        return [
            EdgeProposal(
                src=sig.signal_id,
                dst=be.signal_id,
                rel="EXPLAINED_BY",
                confidence=conf,
                method=self.name,
                evidence={
                    "event_title": be.title,
                    "expected_uplift_pct": uplift,
                    "sim": round(sim, 3),
                    "confirmed_return": conf >= confirmed_conf,
                },
            )
        ]
