"""Poisson burst detector for discrete high-volume alerts and complaints (PLAN.md §12)."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

from scipy.stats import poisson

from riskweave.models.common import SourceType
from riskweave.models.records import Signal
from riskweave.models.temporal import EpisodeSummary


@dataclass(frozen=True)
class BurstDayResult:
    day: datetime
    count: int
    baseline_rate: float
    p_value: float
    ratio: float
    is_burst: bool


@dataclass
class BurstRun:
    episode_id: str
    source_type: SourceType
    key: str
    entity_id: str
    start: datetime
    end: datetime
    peak_ratio: float
    min_p_value: float
    total_count: int
    status: str


def _poisson_upper_tail(k_min: int, lam: float) -> float:
    """Fast exact P(X >= k_min) for X ~ Poisson(lam)."""
    if k_min <= 0:
        return 1.0
    if lam <= 0.0:
        return 0.0
    if lam > 700.0:
        return float(poisson.sf(k_min - 1, lam))
    term = math.exp(-lam)
    cdf = term
    for i in range(1, k_min):
        term *= lam / float(i)
        cdf += term
    return max(0.0, min(1.0, 1.0 - cdf))


def detect_poisson_bursts(
    daily_counts: Sequence[tuple[datetime, int]],
    *,
    baseline_days: int = 14,
    floor_rate: float = 0.5,
    p_threshold: float = 0.01,
    min_count: int = 3,
    min_history_days: int = 7,
) -> list[BurstDayResult]:
    """Evaluate upper-tail Poisson p-values against trailing 14-day mean rate."""
    ordered = sorted(daily_counts, key=lambda item: item[0])
    results: list[BurstDayResult] = []
    for idx, (day, count) in enumerate(ordered):
        start_idx = max(0, idx - baseline_days)
        hist = [c for _, c in ordered[start_idx:idx]]
        if len(hist) < min_history_days:
            results.append(
                BurstDayResult(day=day, count=count, baseline_rate=floor_rate, p_value=1.0, ratio=1.0, is_burst=False)
            )
            continue
        lam = max(floor_rate, sum(hist) / float(len(hist)))
        ratio = count / lam
        if count < min_count:
            pval = 1.0
            is_b = False
        else:
            pval = _poisson_upper_tail(count, lam)
            is_b = pval < p_threshold
        results.append(
            BurstDayResult(
                day=day,
                count=count,
                baseline_rate=round(lam, 3),
                p_value=pval,
                ratio=round(ratio, 3),
                is_burst=is_b,
            )
        )
    return results


def merge_burst_episodes(
    *,
    source_type: SourceType,
    key: str,
    entity_id: str,
    day_results: Sequence[BurstDayResult],
    latest_tick: datetime,
) -> list[BurstRun]:
    """Merge consecutive burst days into BurstEpisode runs."""
    runs: list[BurstRun] = []
    active: BurstRun | None = None

    for res in day_results:
        if res.is_burst:
            if active is not None and (res.day - active.end.replace(hour=0, minute=0, second=0, microsecond=0)).days <= 1:
                active.end = res.day + timedelta(hours=23, minutes=59)
                active.peak_ratio = max(active.peak_ratio, res.ratio)
                active.min_p_value = min(active.min_p_value, res.p_value)
                active.total_count += res.count
            else:
                raw = f"BURST|{source_type}|{key}|{entity_id}|{res.day.date().isoformat()}"
                ep_id = "EP-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
                active = BurstRun(
                    episode_id=ep_id,
                    source_type=source_type,
                    key=key,
                    entity_id=entity_id,
                    start=res.day,
                    end=res.day + timedelta(hours=23, minutes=59),
                    peak_ratio=res.ratio,
                    min_p_value=res.p_value,
                    total_count=res.count,
                    status="OPEN",
                )
                runs.append(active)
        else:
            if active is not None:
                active.status = "CLOSED"
                active = None

    for run in runs:
        if (latest_tick - run.end).total_seconds() > 86400:
            run.status = "CLOSED"
    return runs


# Records that name no application are grouped under this key; a burst of them links to nothing.
NO_APPLICATION = "GLOBAL"


def burst_to_signal(run: BurstRun, *, available_at: datetime) -> Signal:
    """Convert a BurstRun into a canonical BURST_EPISODE Signal."""
    sev = min(1.0, max(0.2, math.log2(max(1.0, run.peak_ratio)) / 3.0))
    title = f"Volume burst: {run.key} ({run.source_type}) on {run.entity_id}"
    desc = (
        f"Burst of {run.total_count} {run.source_type} ({run.key}) records on {run.entity_id}; "
        f"peak_ratio={run.peak_ratio:.2f}x baseline (p={run.min_p_value:.4g})."
    )
    return Signal(
        signal_id=f"SIG-{run.episode_id.lower()}",
        source_type=SourceType.BURST_EPISODE,
        source_record_id=run.episode_id,
        version=1,
        title=title,
        description=desc,
        category=run.key,
        severity_raw=f"ratio={run.peak_ratio:.2f}",
        severity=round(sev, 4),
        status=run.status,
        event_time=run.start,
        event_end=run.end,
        available_at=max(available_at, run.start),
        entity_refs={"application": [run.entity_id]} if run.entity_id != NO_APPLICATION else {},
        metrics={
            "peak_ratio": round(run.peak_ratio, 3),
            "p_value": round(run.min_p_value, 6),
            "total_count": float(run.total_count),
        },
        flags=["src_sys:temporal", f"burst_source:{run.source_type}"],
        retracted=False,
    )


def burst_to_summary(run: BurstRun) -> EpisodeSummary:
    return EpisodeSummary(
        episode_id=run.episode_id,
        kind="BURST",
        metric_or_key=f"{run.source_type}:{run.key}",
        entity_id=run.entity_id,
        start=run.start,
        end=run.end,
        peak_z=round(run.peak_ratio, 3),
        direction="up",
        recurrence=0,
        status="OPEN" if run.status == "OPEN" else "CLOSED",
    )
