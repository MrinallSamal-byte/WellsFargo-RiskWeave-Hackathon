"""Seasonality-aware robust baseline (median + MAD) and robust z-score (PLAN.md §12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class BaselineStats:
    median: float
    mad: float
    effective_mad: float
    n_points: int


def compute_baseline(
    timestamps: Sequence[datetime],
    values: Sequence[float | None],
    target_t: datetime,
    *,
    baseline_days: int = 14,
    min_points: int = 48,
    min_mad: float = 0.01,
    is_hourly: bool = True,
) -> BaselineStats | None:
    """Compute trailing weekday/weekend (+hour bucket if hourly) median and MAD excluding last 24h."""
    import bisect

    cutoff_end = target_t - timedelta(hours=24) if is_hourly else target_t - timedelta(days=1)
    cutoff_start = cutoff_end - timedelta(days=baseline_days)
    target_weekend = target_t.weekday() >= 5
    target_hour = target_t.hour

    # Use binary search when timestamps are sorted (standard case) for O(window) instead of O(N)
    lo = bisect.bisect_left(timestamps, cutoff_start) if timestamps else 0
    hi = bisect.bisect_left(timestamps, cutoff_end) if timestamps else 0
    if lo > 0 and timestamps[0] > timestamps[-1]:
        lo, hi = 0, len(timestamps)

    all_trailing: list[float] = []
    same_daytype: list[float] = []
    same_bucket: list[float] = []

    for idx in range(lo, hi):
        ts = timestamps[idx]
        val = values[idx]
        if val is None or np.isnan(val):
            continue
        if ts < cutoff_start or ts >= cutoff_end:
            continue
        fval = float(val)
        all_trailing.append(fval)
        is_wknd = ts.weekday() >= 5
        if is_wknd == target_weekend:
            same_daytype.append(fval)
            if is_hourly and ts.hour == target_hour:
                same_bucket.append(fval)

    if len(all_trailing) < min_points:
        return None

    if is_hourly and len(same_bucket) >= 3:
        pool_list = same_bucket
    elif len(same_daytype) >= max(4, min_points // 4):
        pool_list = same_daytype
    else:
        pool_list = all_trailing

    n = len(pool_list)
    sorted_pool = sorted(pool_list)
    mid = n // 2
    med = sorted_pool[mid] if (n % 2 == 1) else 0.5 * (sorted_pool[mid - 1] + sorted_pool[mid])
    devs = sorted(abs(v - med) for v in sorted_pool)
    mad = devs[mid] if (n % 2 == 1) else 0.5 * (devs[mid - 1] + devs[mid])
    floor = max(0.01 * abs(med), min_mad)
    eff_mad = max(mad, floor)
    return BaselineStats(median=float(med), mad=float(mad), effective_mad=float(eff_mad), n_points=n)


def robust_z(x: float, stats: BaselineStats) -> float:
    """Return robust z-score (x - median) / (1.4826 * effective_mad)."""
    return float((x - stats.median) / (1.4826 * stats.effective_mad))


def compute_day_z_fast(
    epoch_hours: Sequence[int],
    float_vals: Sequence[float | None],
    is_wknds: Sequence[bool],
    hours_of_day: Sequence[int],
    day_indices: Sequence[int],
    *,
    baseline_days: int = 14,
    min_points: int = 48,
    min_mad: float = 0.01,
) -> list[float]:
    """Compute robust z-scores for a day's points using pre-extracted arrays & sliding bounds."""
    n_total = len(epoch_hours)
    if not day_indices or n_total == 0:
        return []

    win_hours = baseline_days * 24
    lo = 0
    hi = 0
    z_out: list[float] = []

    for p_idx in day_indices:
        v_target = float_vals[p_idx]
        if v_target is None or v_target != v_target:
            continue
        t_h = epoch_hours[p_idx]
        c_end = t_h - 24
        c_start = c_end - win_hours
        while lo < n_total and epoch_hours[lo] < c_start:
            lo += 1
        while hi < n_total and epoch_hours[hi] < c_end:
            hi += 1

        t_wknd = is_wknds[p_idx]
        t_hr = hours_of_day[p_idx]
        valid_count = 0
        same_daytype: list[float] = []
        same_bucket: list[float] = []
        all_trailing: list[float] = []

        for k in range(lo, hi):
            vk = float_vals[k]
            if vk is None or vk != vk:
                continue
            valid_count += 1
            all_trailing.append(vk)
            if is_wknds[k] == t_wknd:
                same_daytype.append(vk)
                if hours_of_day[k] == t_hr:
                    same_bucket.append(vk)

        if valid_count < min_points:
            continue
        if len(same_bucket) >= 3:
            pool = same_bucket
        elif len(same_daytype) >= max(4, min_points // 4):
            pool = same_daytype
        else:
            pool = all_trailing

        npool = len(pool)
        pool.sort()
        mid = npool // 2
        med = pool[mid] if (npool & 1) else 0.5 * (pool[mid - 1] + pool[mid])
        devs = [abs(x - med) for x in pool]
        devs.sort()
        mad = devs[mid] if (npool & 1) else 0.5 * (devs[mid - 1] + devs[mid])
        floor = max(0.01 * abs(med), min_mad)
        eff_mad = mad if mad > floor else floor
        z_out.append((float(v_target) - med) / (1.4826 * eff_mad))

    return z_out
