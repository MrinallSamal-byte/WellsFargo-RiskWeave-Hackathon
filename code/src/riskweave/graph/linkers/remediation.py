"""RemediationLinker connecting fixes/changes to defects/issues (PLAN.md §11.2)."""

from __future__ import annotations

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


class RemediationLinker:
    name = "remediation"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        if signal.source_type != SourceType.CHANGE:
            return []
        if "fix" not in f"{signal.title} {signal.description}".lower():
            return []
        chg_apps = set(signal.entity_refs.get("application", []))
        if not chg_apps:
            return []
        proposals: list[EdgeProposal] = []
        for d_sig in ctx.signals_by_type.get(str(SourceType.DEFECT), []):
            if d_sig.signal_id not in ctx.store.g:
                continue
            if chg_apps & set(d_sig.entity_refs.get("application", [])):
                if d_sig.event_time <= signal.event_time:
                    sim = ctx.matcher.similarity(f"{signal.title} {signal.description}", f"{d_sig.title} {d_sig.description}")
                    if sim >= 0.20:
                        proposals.append(
                            EdgeProposal(
                                src=signal.signal_id,
                                dst=d_sig.signal_id,
                                rel="REMEDIATES",
                                confidence=round(min(0.85, 0.4 + sim), 4),
                                method=self.name,
                                evidence={"sim": round(sim, 3)},
                            )
                        )
        return proposals
