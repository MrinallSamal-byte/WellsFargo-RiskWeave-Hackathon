"""Entity inference linker using reference KG structure without hard-coded IDs (PLAN.md §11.4)."""

from __future__ import annotations

import re

from riskweave.graph.linkers.base import LinkerContext
from riskweave.models.common import SourceType
from riskweave.models.graph import EdgeProposal
from riskweave.models.records import Signal


class EntityInferenceLinker:
    name = "entity_inference"
    version = 1

    def link(self, signal: Signal, ctx: LinkerContext) -> list[EdgeProposal]:
        proposals: list[EdgeProposal] = []
        g = ctx.store.g
        src = signal.signal_id

        direct_apps = list(signal.entity_refs.get("application", []))
        direct_vendors = list(signal.entity_refs.get("vendor", []))
        direct_kris = list(signal.entity_refs.get("kri", []))
        direct_controls = list(signal.entity_refs.get("control", []))

        # 1. If a complaint (or other signal) lacks an explicit application, infer Process + supporting Apps from text/title
        if not direct_apps and not direct_vendors and not direct_kris and not direct_controls:
            blob = f"{signal.title} {signal.description} {signal.category or ''}".lower()
            tokens = set(re.findall(r"[a-z0-9]{3,}", blob))
            matched_procs: list[str] = []
            for nid, data in sorted(g.nodes(data=True)):
                if data.get("node_type") != "Process":
                    continue
                pname_tokens = set(re.findall(r"[a-z0-9]{3,}", str(data.get("label", "")).lower()))
                pid_suffix = nid.split("-", 1)[-1].lower()
                if (pid_suffix and pid_suffix in tokens) or (tokens & pname_tokens):
                    matched_procs.append(nid)
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=nid,
                            rel="AFFECTS",
                            confidence=0.80,
                            method=self.name,
                            evidence={"inferred_from": "process_name_match"},
                        )
                    )
            for pid in matched_procs:
                for app_id, _, edata in g.in_edges(pid, data=True):
                    if edata.get("rel") == "SUPPORTS" and g.nodes.get(app_id, {}).get("node_type") == "Application":
                        conf = 0.60 if "channel:app" in signal.flags else 0.50
                        proposals.append(
                            EdgeProposal(
                                src=src,
                                dst=app_id,
                                rel="AFFECTS",
                                confidence=conf,
                                method=self.name,
                                evidence={"inferred_via": pid},
                            )
                        )

        # 2. KRI -> targets its KRIDefinition MONITORS
        for kid in direct_kris:
            if kid not in g:
                continue
            for _, dst, edata in g.out_edges(kid, data=True):
                if edata.get("rel") == "MONITORS":
                    dst_type = g.nodes.get(dst, {}).get("node_type")
                    if dst_type == "FailureMode":
                        st_low = (signal.status or "").strip().lower()
                        if st_low in {"amber", "red"} or "RISING_KRI" in signal.flags:
                            proposals.append(
                                EdgeProposal(
                                    src=src,
                                    dst=dst,
                                    rel="INDICATES",
                                    confidence=0.90,
                                    method="explicit_kri",
                                    evidence={"kri": kid},
                                )
                            )
                    else:
                        proposals.append(
                            EdgeProposal(
                                src=src,
                                dst=dst,
                                rel="AFFECTS",
                                confidence=0.90,
                                method=self.name,
                                evidence={"kri_monitors": kid},
                            )
                        )
                        # If KRI monitors a Control, also infer apps that control OPERATES_ON
                        if dst_type == "Control":
                            for _, app_dst, c_ed in g.out_edges(dst, data=True):
                                if c_ed.get("rel") == "OPERATES_ON":
                                    proposals.append(
                                        EdgeProposal(
                                            src=src,
                                            dst=app_dst,
                                            rel="AFFECTS",
                                            confidence=0.75,
                                            method=self.name,
                                            evidence={"kri_control": dst},
                                        )
                                    )

        # 3. Control -> apps it OPERATES_ON
        for cid in direct_controls:
            if cid not in g:
                continue
            for _, dst, edata in g.out_edges(cid, data=True):
                if edata.get("rel") == "OPERATES_ON" and g.nodes.get(dst, {}).get("node_type") == "Application":
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=dst,
                            rel="AFFECTS",
                            confidence=0.80,
                            method=self.name,
                            evidence={"via_control": cid},
                        )
                    )

        # 4. Signal affecting Application -> Processes it SUPPORTS
        for aid in direct_apps:
            if aid not in g:
                continue
            for _, dst, edata in g.out_edges(aid, data=True):
                if edata.get("rel") == "SUPPORTS":
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=dst,
                            rel="AFFECTS",
                            confidence=0.70,
                            method=self.name,
                            evidence={"via_supports": aid},
                        )
                    )

        # 5. Signal with Vendor ref -> Applications that DEPENDS_ON that vendor
        for vid in direct_vendors:
            if vid not in g:
                continue
            for app_id, _, edata in g.in_edges(vid, data=True):
                if edata.get("rel") == "DEPENDS_ON" and g.nodes.get(app_id, {}).get("node_type") == "Application":
                    crit = int(g.nodes[app_id].get("props", {}).get("criticality", 2))
                    crit_factor = max(0.4, 1.15 - 0.15 * crit)
                    proposals.append(
                        EdgeProposal(
                            src=src,
                            dst=app_id,
                            rel="AFFECTS",
                            confidence=round(0.50 * crit_factor, 4),
                            method=self.name,
                            evidence={"via_vendor": vid},
                        )
                    )

        # 6. Anomaly/Burst episodes: inherit KRI/Process links if applicable
        if signal.source_type in (SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE):
            for aid in direct_apps:
                if aid in g:
                    for _, dst, edata in g.out_edges(aid, data=True):
                        if edata.get("rel") == "SUPPORTS":
                            proposals.append(
                                EdgeProposal(
                                    src=src,
                                    dst=dst,
                                    rel="AFFECTS",
                                    confidence=0.70,
                                    method=self.name,
                                    evidence={"episode_supports": aid},
                                )
                            )

        return proposals
