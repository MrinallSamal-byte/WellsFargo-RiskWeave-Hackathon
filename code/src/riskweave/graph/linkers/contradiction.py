"""ContradictionLinker identifying opposing evidence without auto-resolving it (PLAN.md §11.9)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType, ensure_utc
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


def _signal_apps(signal: Signal, ctx: LinkerContext) -> set[str]:
    apps = set(signal.entity_refs.get("application", []))
    if signal.signal_id in ctx.store.g:
        for _, dst, data in ctx.store.g.out_edges(signal.signal_id, data=True):
            if data.get("rel") == "AFFECTS" and ctx.store.g.nodes.get(dst, {}).get("node_type") == "Application":
                apps.add(dst)
    return apps


def _within_days(a: datetime, b: datetime, days: float = 7.0) -> bool:
    return abs((a - b).total_seconds()) <= days * 86400.0


def _test_period_covers(test_sig: Signal, target_sig: Signal, ctx: LinkerContext) -> bool:
    """Check if the control test's sampled period_end covers target_sig.event_time (EC-25)."""
    rid = test_sig.source_record_id
    if rid in ctx.period_end_cache:
        period_end_str = ctx.period_end_cache[rid]
    else:
        period_end_str = None
        if hasattr(ctx.store, "engine"):
            from sqlalchemy import select
            from riskweave.db.schema import raw_record
            from riskweave.db.session import get_connection
            import json

            with get_connection(ctx.store.engine) as conn:
                row = conn.execute(
                    select(raw_record.c.payload_json)
                    .where(raw_record.c.source_record_id == rid)
                    .order_by(raw_record.c.version.desc())
                ).first()
                if row:
                    payload = json.loads(row[0])
                    period_end_str = payload.get("period_end")
        ctx.period_end_cache[rid] = period_end_str
    if period_end_str:
        try:
            p_end = ensure_utc(period_end_str)
            return p_end >= target_sig.event_time
        except Exception:  # noqa: BLE001
            pass
    return test_sig.event_time >= target_sig.event_time


class ContradictionLinker:
    name = "contradiction"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        proposals: list[EdgeProposal] = []
        harm_types = {SourceType.INCIDENT, SourceType.ANOMALY_EPISODE, SourceType.ISSUE}

        if signal.source_type == SourceType.CONTROL_TEST and (signal.status or "").lower() == "effective":
            test_apps = _signal_apps(signal, ctx)
            for ht in harm_types:
                for harm in ctx.signals_by_type.get(str(ht), []):
                    if harm.signal_id not in ctx.store.g:
                        continue
                    if not _within_days(signal.event_time, harm.event_time, 7.0):
                        continue
                    if not (test_apps & _signal_apps(harm, ctx)):
                        continue
                    covers = _test_period_covers(signal, harm, ctx)
                    conf = 0.70 if covers else 0.40
                    caveat = "" if covers else "test period does not cover the event"
                    proposals.append(
                        EdgeProposal(
                            src=signal.signal_id,
                            dst=harm.signal_id,
                            rel="CONTRADICTS",
                            confidence=conf,
                            method=self.name,
                            evidence={"covers_period": covers, "caveat": caveat, "reason": "effective_control_vs_harm"},
                        )
                    )

        elif signal.source_type in harm_types:
            sig_apps = _signal_apps(signal, ctx)
            sig_vendors = set(signal.entity_refs.get("vendor", []))

            # Check against Effective control tests
            for ct in ctx.signals_by_type.get(str(SourceType.CONTROL_TEST), []):
                if ct.signal_id not in ctx.store.g or (ct.status or "").lower() != "effective":
                    continue
                if _within_days(ct.event_time, signal.event_time, 7.0) and (sig_apps & _signal_apps(ct, ctx)):
                    covers = _test_period_covers(ct, signal, ctx)
                    conf = 0.70 if covers else 0.40
                    caveat = "" if covers else "test period does not cover the event"
                    proposals.append(
                        EdgeProposal(
                            src=ct.signal_id,
                            dst=signal.signal_id,
                            rel="CONTRADICTS",
                            confidence=conf,
                            method=self.name,
                            evidence={"covers_period": covers, "caveat": caveat, "reason": "effective_control_vs_harm"},
                        )
                    )

            # Check against positive vendor notices
            if signal.source_type == SourceType.INCIDENT:
                for be in ctx.signals_by_type.get(str(SourceType.BUSINESS_EVENT), []):
                    if be.signal_id not in ctx.store.g or (be.category or "").lower() != "vendor_notice":
                        continue
                    txt = f"{be.title} {be.description}".lower()
                    if "operational" not in txt and "no incident" not in txt:
                        continue
                    if not _within_days(be.event_time, signal.event_time, 7.0):
                        continue
                    be_apps = _signal_apps(be, ctx)
                    vendor_hit = any(v.lower() in txt for v in sig_vendors)
                    if vendor_hit or (sig_apps & be_apps):
                        proposals.append(
                            EdgeProposal(
                                src=be.signal_id,
                                dst=signal.signal_id,
                                rel="CONTRADICTS",
                                confidence=0.80,
                                method=self.name,
                                evidence={"covers_period": True, "reason": "vendor_operational_notice_vs_incident"},
                            )
                        )

        elif signal.source_type == SourceType.BUSINESS_EVENT and (signal.category or "").lower() == "vendor_notice":
            txt = f"{signal.title} {signal.description}".lower()
            if "operational" in txt or "no incident" in txt:
                be_apps = _signal_apps(signal, ctx)
                for inc in ctx.signals_by_type.get(str(SourceType.INCIDENT), []):
                    if inc.signal_id not in ctx.store.g:
                        continue
                    if not _within_days(signal.event_time, inc.event_time, 7.0):
                        continue
                    inc_vendors = set(inc.entity_refs.get("vendor", []))
                    if any(v.lower() in txt for v in inc_vendors) or (be_apps & _signal_apps(inc, ctx)):
                        proposals.append(
                            EdgeProposal(
                                src=signal.signal_id,
                                dst=inc.signal_id,
                                rel="CONTRADICTS",
                                confidence=0.80,
                                method=self.name,
                                evidence={"covers_period": True, "reason": "vendor_operational_notice_vs_incident"},
                            )
                        )

        elif signal.source_type == SourceType.KRI and (signal.status or "").lower() == "green":
            kri_apps = _signal_apps(signal, ctx)
            # Also check vendors/apps monitored by this KRI
            for kid in signal.entity_refs.get("kri", []):
                if kid in ctx.store.g:
                    for _, dst, data in ctx.store.g.out_edges(kid, data=True):
                        if data.get("rel") == "MONITORS" and ctx.store.g.nodes.get(dst, {}).get("node_type") == "Vendor":
                            for app_id, _, dep in ctx.store.g.in_edges(dst, data=True):
                                if dep.get("rel") == "DEPENDS_ON":
                                    kri_apps.add(app_id)
            for ht in (SourceType.ANOMALY_EPISODE, SourceType.INCIDENT):
                for harm in ctx.signals_by_type.get(str(ht), []):
                    if harm.signal_id not in ctx.store.g or harm.severity < 0.4:
                        continue
                    harm_ref = harm.event_end or harm.event_time
                    if (
                        harm.event_time - timedelta(days=1) <= signal.event_time <= harm_ref + timedelta(days=5)
                        and (kri_apps & _signal_apps(harm, ctx))
                    ):
                        proposals.append(
                            EdgeProposal(
                                src=signal.signal_id,
                                dst=harm.signal_id,
                                rel="CONTRADICTS",
                                confidence=0.50,
                                method=self.name,
                                evidence={"covers_period": True, "reason": "green_kri_vs_incident_or_anomaly"},
                            )
                        )

        elif signal.source_type == SourceType.COMPLAINT and "NO_FAULT_FOUND" in str(signal.severity_raw or "").upper():
            comp_apps = _signal_apps(signal, ctx)
            for inc in ctx.signals_by_type.get(str(SourceType.INCIDENT), []):
                if inc.signal_id not in ctx.store.g:
                    continue
                if _within_days(signal.event_time, inc.event_time, 7.0) and (comp_apps & _signal_apps(inc, ctx)):
                    proposals.append(
                        EdgeProposal(
                            src=signal.signal_id,
                            dst=inc.signal_id,
                            rel="CONTRADICTS",
                            confidence=0.30,
                            method=self.name,
                            evidence={"covers_period": True, "reason": "no_fault_complaint_vs_incident"},
                        )
                    )

        return proposals
