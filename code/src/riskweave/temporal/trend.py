"""Statistical trend, rate-ratio, and persistence functions (PLAN.md §12)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from scipy.stats import binomtest, kendalltau


@dataclass(frozen=True)
class RateRatioResult:
    rate_ratio: float
    p_value: float


@dataclass(frozen=True)
class SeverityTrendResult:
    tau: float
    p_value: float


@dataclass(frozen=True)
class PersistenceResult:
    active_day_ratio: float
    longest_streak: int
    recurrences: int


def rate_ratio_test(
    k_recent: int,
    t_recent: float,
    k_prior: int,
    t_prior: float,
) -> RateRatioResult:
    """Conditional binomial exact test comparing recent event rate vs prior baseline (PLAN.md §12)."""
    if t_recent <= 0 or t_prior <= 0:
        return RateRatioResult(rate_ratio=1.0, p_value=1.0)
    total_k = k_recent + k_prior
    if total_k == 0:
        return RateRatioResult(rate_ratio=1.0, p_value=1.0)
    prior_rate = (k_prior + 0.5) / t_prior
    recent_rate = k_recent / t_recent
    rr = recent_rate / prior_rate
    expected_p = t_recent / (t_recent + t_prior)
    res = binomtest(k_recent, total_k, expected_p, alternative="greater")
    return RateRatioResult(rate_ratio=float(rr), p_value=float(res.pvalue))


def severity_trend(times: Sequence[datetime], severities: Sequence[float]) -> SeverityTrendResult:
    """Kendall tau trend test over chronologically ordered severities (PLAN.md §12)."""
    if len(times) < 4 or len(times) != len(severities):
        return SeverityTrendResult(tau=0.0, p_value=1.0)
    pairs = sorted(zip(times, severities), key=lambda p: p[0])
    x = [p[0].timestamp() for p in pairs]
    y = [float(p[1]) for p in pairs]
    if len(set(y)) <= 1:
        return SeverityTrendResult(tau=0.0, p_value=1.0)
    res = kendalltau(x, y)
    tau = 0.0 if math.isnan(float(res.statistic)) else float(res.statistic)
    pval = 1.0 if math.isnan(float(res.pvalue)) else float(res.pvalue)
    return SeverityTrendResult(tau=tau, p_value=pval)


def persistence(
    active_day_indices: Sequence[int],
    window_days: int = 14,
    *,
    min_quiet_gap: int = 2,
) -> PersistenceResult:
    """Compute active-day ratio, longest consecutive streak, and episode recurrence count."""
    if not active_day_indices or window_days <= 0:
        return PersistenceResult(active_day_ratio=0.0, longest_streak=0, recurrences=0)
    sorted_days = sorted(set(active_day_indices))
    ratio = min(1.0, len(sorted_days) / float(window_days))

    longest = 1
    current = 1
    episodes = 1
    for prev_d, cur_d in zip(sorted_days, sorted_days[1:]):
        diff = cur_d - prev_d
        if diff == 1:
            current += 1
            longest = max(longest, current)
        else:
            current = 1
            if diff > min_quiet_gap:
                episodes += 1
    recurrences = max(0, episodes - 1)
    return PersistenceResult(active_day_ratio=float(ratio), longest_streak=longest, recurrences=recurrences)
