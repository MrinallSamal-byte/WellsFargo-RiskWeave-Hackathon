"""Telemetry gap detection and lead-lag cross-correlation (PLAN.md §12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

import numpy as np

from riskweave.models.temporal import DataGap


def detect_gaps(
    *,
    entity_id: str,
    metric_id: str,
    timestamps: Sequence[datetime],
    values: Sequence[float | None],
    start: datetime,
    end: datetime,
    expected_freq_hours: int = 1,
    min_missing_consecutive: int = 3,
) -> list[DataGap]:
    """Identify intervals where >= min_missing_consecutive expected points are absent or NaN."""
    if expected_freq_hours <= 0 or end < start:
        return []
    import bisect

    step = timedelta(hours=expected_freq_hours)
    lo = bisect.bisect_left(timestamps, start) if timestamps and timestamps[0] <= timestamps[-1] else 0
    hi = bisect.bisect_right(timestamps, end + step) if timestamps and timestamps[0] <= timestamps[-1] else len(timestamps)
    present_map: dict[datetime, float | None] = {}
    for idx in range(lo, hi):
        ts = timestamps[idx]
        val = values[idx]
        norm = ts.replace(minute=0, second=0, microsecond=0) if expected_freq_hours == 1 else ts
        present_map[norm] = val

    gaps: list[DataGap] = []
    cur = start.replace(minute=0, second=0, microsecond=0) if expected_freq_hours == 1 else start
    missing_run_start: datetime | None = None
    missing_count = 0

    while cur <= end:
        val = present_map.get(cur)
        is_missing = (val is None) or (val != val)
        if is_missing:
            if missing_run_start is None:
                missing_run_start = cur
            missing_count += 1
        else:
            if missing_run_start is not None and missing_count >= min_missing_consecutive:
                gaps.append(
                    DataGap(
                        entity_id=entity_id,
                        metric_id=metric_id,
                        start=missing_run_start,
                        end=cur - step,
                        expected_points=missing_count,
                        missing_points=missing_count,
                        reason="MISSING_POINTS",
                    )
                )
            missing_run_start = None
            missing_count = 0
        cur += step

    if missing_run_start is not None and missing_count >= min_missing_consecutive:
        gaps.append(
            DataGap(
                entity_id=entity_id,
                metric_id=metric_id,
                start=missing_run_start,
                end=end,
                expected_points=missing_count,
                missing_points=missing_count,
                reason="MISSING_POINTS",
            )
        )
    return gaps


@dataclass(frozen=True)
class LeadLagResult:
    best_lag: int
    correlation: float


def lead_lag(
    series_a: Sequence[float],
    series_b: Sequence[float],
    *,
    max_lag: int = 5,
    min_overlap: int = 10,
) -> LeadLagResult | None:
    """Pearson correlation on daily differenced series across lags 0..max_lag (PLAN.md §12)."""
    a = np.asarray(series_a, dtype=float)
    b = np.asarray(series_b, dtype=float)
    n = min(len(a), len(b))
    if n < min_overlap + 1:
        return None
    da = np.diff(a[:n])
    db = np.diff(b[:n])

    best_lag = 0
    best_corr = -1.0
    for lag in range(0, max_lag + 1):
        xa = da[: len(da) - lag] if lag > 0 else da
        xb = db[lag:]
        if len(xa) < min_overlap:
            continue
        if np.std(xa) < 1e-9 or np.std(xb) < 1e-9:
            continue
        corr = float(np.corrcoef(xa, xb)[0, 1])
        if not np.isnan(corr) and corr > best_corr:
            best_corr = corr
            best_lag = lag
    if best_corr < 0:
        return None
    return LeadLagResult(best_lag=best_lag, correlation=best_corr)
