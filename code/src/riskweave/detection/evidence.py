"""Evidence weighting formula (PLAN.md §13.2, EC-26, EC-54, EC-56)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from riskweave.models.common import SourceType
from riskweave.models.graph import LinkInfo
from riskweave.models.records import Signal


DERIVED_TYPES = frozenset({SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE})


def origin_source_type(sig: Signal) -> SourceType:
    """The feed a signal's information really comes from (PLAN.md §13.4)."""
    if sig.source_type == SourceType.ANOMALY_EPISODE:
        return SourceType.TELEMETRY
    if sig.source_type == SourceType.BURST_EPISODE:
        origin = next((f.split(":", 1)[1] for f in sig.flags if f.startswith("burst_source:")), None)
        if origin:
            return SourceType(origin)
    return sig.source_type


def counted_source_type(sig: Signal, raw_types: set[SourceType]) -> SourceType:
    """Type to count when asking how many kinds of source agree.

    A volume burst is a count of records. When those records are in evidence themselves, the burst is not one more
    kind of source corroborating them. This can only lower a count, never raise it.
    """
    origin = origin_source_type(sig)
    return origin if origin in raw_types else sig.source_type


@dataclass(frozen=True)
class WeightedEvidence:
    signal: Signal
    link: LinkInfo
    weight: float
    severity_term: float
    link_term: float
    reliability_term: float
    decay_term: float
    explained_term: float
    disputed_term: float
    iso_term: float
    explained_conf: float
    explained_by_label: str = ""


def compute_evidence_weight(
    sig: Signal,
    link: LinkInfo,
    sim_now: datetime,
    rules: dict[str, Any],
    *,
    explained_conf: float = 0.0,
    explained_by_label: str = "",
    force_undisputed: bool = False,
    hypothesis_id: str | None = None,
) -> WeightedEvidence:
    """Compute w(s) = sev * link * rel * decay * expl * (1 - 0.5*disputed) * iso."""
    # EC-56: system-generated record re-ingested from RiskWeave itself gets 0 weight on originating hypothesis
    if "src_sys:riskweave" in sig.flags:
        if hypothesis_id is None or f"origin:{hypothesis_id}" in sig.flags:
            return WeightedEvidence(
                signal=sig,
                link=link,
                weight=0.0,
                severity_term=0.0,
                link_term=link.confidence,
                reliability_term=0.0,
                decay_term=0.0,
                explained_term=1.0,
                disputed_term=1.0,
                iso_term=1.0,
                explained_conf=explained_conf,
                explained_by_label=explained_by_label,
            )

    if sig.retracted:
        return WeightedEvidence(
            signal=sig,
            link=link,
            weight=0.0,
            severity_term=0.0,
            link_term=link.confidence,
            reliability_term=0.0,
            decay_term=0.0,
            explained_term=1.0,
            disputed_term=1.0,
            iso_term=1.0,
            explained_conf=explained_conf,
            explained_by_label=explained_by_label,
        )

    sev = float(sig.severity)
    if sig.source_type == SourceType.KRI and (sig.status or "").lower() == "green":
        if "RISING_KRI" in sig.flags:
            sev = max(sev, 0.25)

    rel_map = rules.get("source_reliability", {})
    rel = float(rel_map.get(str(sig.source_type), 0.5))

    half_lives = rules.get("half_life_days", {})
    default_hl = float(half_lives.get("default", 7.0))
    hl = float(half_lives.get(str(sig.source_type), default_hl))

    # Decay exceptions (EC-54 & §13.2)
    status_low = (sig.status or "").strip().lower()
    if sig.source_type == SourceType.ISSUE and status_low not in {"closed", "resolved", "risk accepted"}:
        decay = 1.0
    elif sig.source_type in {SourceType.ANOMALY_EPISODE, SourceType.BURST_EPISODE}:
        if status_low == "open":
            decay = 1.0
        else:
            ref_t = sig.event_end or sig.event_time
            age_days = max(0.0, (sim_now - ref_t).total_seconds() / 86400.0)
            decay = 0.5 ** (age_days / max(hl, 0.1))
    else:
        age_days = max(0.0, (sim_now - sig.event_time).total_seconds() / 86400.0)
        decay = 0.5 ** (age_days / max(hl, 0.1))

    expl_cfg = rules.get("explained_by", {})
    expl_factor = float(expl_cfg.get("weight_factor", 0.20))
    expl = expl_factor if explained_conf >= 0.80 else 1.0

    is_disputed = (not force_undisputed) and (link.disputed or ("DISPUTED" in sig.flags))
    disp_term = 0.5 if is_disputed else 1.0

    iso_term = 0.3 if ("ISOLATED_SPIKE" in sig.flags) else 1.0

    w = sev * float(link.confidence) * rel * decay * expl * disp_term * iso_term
    return WeightedEvidence(
        signal=sig,
        link=link,
        weight=round(w, 6),
        severity_term=round(sev, 4),
        link_term=round(float(link.confidence), 4),
        reliability_term=round(rel, 4),
        decay_term=round(decay, 4),
        explained_term=round(expl, 4),
        disputed_term=round(disp_term, 4),
        iso_term=round(iso_term, 4),
        explained_conf=round(explained_conf, 4),
        explained_by_label=explained_by_label,
    )
