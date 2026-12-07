"""Explicit ID linker creating AFFECTS, TESTS, OBSERVES, INTRODUCED_BY, REMEDIATES edges (PLAN.md §11.3)."""

from __future__ import annotations

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


class ExplicitLinker:
    name = "explicit"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        proposals: list[EdgeProposal] = []
        src = signal.signal_id

        for ref_type, ids in sorted(signal.entity_refs.items()):
            for eid in ids:
                if ref_type in {"application", "process", "vendor", "org_unit"}:
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=eid,
                            rel="AFFECTS",
                            confidence=1.0,
                            method=self.name,
                            evidence={"field": ref_type, "id": eid},
                        )
                    )
                elif ref_type == "control":
                    rel = "TESTS" if signal.source_type == SourceType.CONTROL_TEST else "AFFECTS"
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=eid,
                            rel=rel,
                            confidence=1.0,
                            method=self.name,
                            evidence={"field": "control", "id": eid},
                        )
                    )
                elif ref_type == "kri":
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=eid,
                            rel="OBSERVES",
                            confidence=1.0,
                            method=self.name,
                            evidence={"field": "kri", "id": eid},
                        )
                    )
                elif ref_type == "change":
                    target_sig = ctx.record_id_to_signal_id.get(eid)
                    if target_sig:
                        if signal.source_type == SourceType.DEFECT:
                            proposals.append(
                                EdgeProposal(
                                    src=target_sig,
                                    dst=src,
                                    rel="REMEDIATES",
                                    confidence=1.0,
                                    method=self.name,
                                    evidence={"change_id": eid},
                                )
                            )
                        else:
                            proposals.append(
                                EdgeProposal(
                                    src=src,
                                    dst=target_sig,
                                    rel="INTRODUCED_BY",
                                    confidence=0.9,
                                    method=self.name,
                                    evidence={"change_id": eid, "candidate": True},
                                )
                            )
        return proposals
