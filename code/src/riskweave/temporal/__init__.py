"""Temporal analytics package exports."""

from riskweave.temporal.baseline import BaselineStats, compute_baseline, robust_z
from riskweave.temporal.bursts import BurstDayResult, BurstRun, detect_poisson_bursts, merge_burst_episodes
from riskweave.temporal.cusum import CusumResult, run_cusum
from riskweave.temporal.episodes import DailyZPoint, EpisodeRun, detect_anomaly_episodes
from riskweave.temporal.ewma import EwmaResult, run_ewma
from riskweave.temporal.gaps import LeadLagResult, detect_gaps, lead_lag
from riskweave.temporal.service import TemporalRepos, TemporalService
from riskweave.temporal.trend import (
    PersistenceResult,
    RateRatioResult,
    SeverityTrendResult,
    persistence,
    rate_ratio_test,
    severity_trend,
)

__all__ = [
    "BaselineStats",
    "BurstDayResult",
    "BurstRun",
    "CusumResult",
    "DailyZPoint",
    "EpisodeRun",
    "EwmaResult",
    "LeadLagResult",
    "PersistenceResult",
    "RateRatioResult",
    "SeverityTrendResult",
    "TemporalRepos",
    "TemporalService",
    "compute_baseline",
    "detect_anomaly_episodes",
    "detect_gaps",
    "detect_poisson_bursts",
    "lead_lag",
    "merge_burst_episodes",
    "persistence",
    "rate_ratio_test",
    "robust_z",
    "run_cusum",
    "run_ewma",
    "severity_trend",
]
