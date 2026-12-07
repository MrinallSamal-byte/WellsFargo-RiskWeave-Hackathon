"""Unit tests for temporal analytics on deterministic arrays (T-TMP-01..08)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from riskweave.temporal.baseline import compute_baseline, robust_z
from riskweave.temporal.bursts import detect_poisson_bursts
from riskweave.temporal.cusum import run_cusum
from riskweave.temporal.episodes import DailyZPoint, detect_anomaly_episodes
from riskweave.temporal.gaps import detect_gaps
from riskweave.temporal.trend import rate_ratio_test, severity_trend


def test_T_TMP_01_08_baseline_weekend_and_robust_z() -> None:
    rng = np.random.Generator(np.random.PCG64(7))
    t0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    ts_list = [t0 + timedelta(hours=h) for h in range(24 * 16)]
    vals = []
    for ts in ts_list:
        base = 75.0 if ts.weekday() >= 5 else 100.0
        vals.append(base + float(rng.normal(0.0, 2.0)))

    target_wkday = t0 + timedelta(days=15, hours=10)  # Wednesday
    b_wkday = compute_baseline(ts_list, vals, target_wkday, baseline_days=14, min_points=48, is_hourly=True)
    assert b_wkday is not None
    assert 96.0 < b_wkday.median < 104.0
    assert abs(robust_z(100.0, b_wkday)) < 1.5

    target_wknd = datetime(2026, 9, 19, 10, 0, tzinfo=timezone.utc)  # Saturday
    b_wknd = compute_baseline(ts_list, vals, target_wknd, baseline_days=14, min_points=48, is_hourly=True)
    assert b_wknd is not None
    assert 71.0 < b_wknd.median < 79.0


def test_T_TMP_02_cusum_detection_delay_and_false_alarm_bound() -> None:
    rng = np.random.Generator(np.random.PCG64(42))
    total_points = 0
    alarm_points = 0
    series_alarms = 0
    for _ in range(200):
        noise = rng.normal(0.0, 1.0, size=20)
        res_default = run_cusum(noise, k=0.5, h=4.0, direction="up_is_bad")
        total_points += len(noise)
        alarm_points += len(res_default.alarm_indices)
        res_strict = run_cusum(noise, k=0.5, h=4.8, direction="up_is_bad")
        if res_strict.alarm_indices:
            series_alarms += 1
    assert alarm_points / total_points < 0.01
    assert series_alarms / 200.0 < 0.05

    # Step change of +1.5 sigma alarms within <= 6 points; +1.0 sigma within <= 10 points
    step_1_5 = [0.0] * 5 + [1.5] * 10
    res_15 = run_cusum(step_1_5, k=0.5, h=4.0, direction="up_is_bad")
    assert res_15.alarm_indices[0] - 5 <= 6

    step_1_0 = [0.0] * 5 + [1.0] * 12
    res_10 = run_cusum(step_1_0, k=0.5, h=4.0, direction="up_is_bad")
    assert res_10.alarm_indices[0] - 5 <= 10


def test_T_TMP_03_04_05_burst_rate_ratio_mann_kendall() -> None:
    d0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    counts = [(d0 + timedelta(days=i), 2 if i < 14 else 12) for i in range(16)]
    b_res = detect_poisson_bursts(counts, p_threshold=0.01, min_count=3)
    assert not any(r.is_burst for r in b_res[:14])
    assert all(r.is_burst for r in b_res[14:])

    rr = rate_ratio_test(k_recent=18, t_recent=7.0, k_prior=10, t_prior=14.0)
    assert rr.rate_ratio > 2.5
    assert rr.p_value < 0.01

    times = [d0 + timedelta(days=i) for i in range(6)]
    st = severity_trend(times, [0.2, 0.35, 0.5, 0.65, 0.8, 0.95])
    assert st.tau > 0.9
    assert st.p_value < 0.05


def test_T_TMP_06_07_gaps_and_spike_vs_episode_recurrence() -> None:
    t0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
    timestamps = [t0 + timedelta(hours=h) for h in range(48)]
    values: list[float | None] = [1.0] * 48
    for h in range(10, 18):  # 8 consecutive missing hours
        values[h] = None
    gaps = detect_gaps(
        entity_id="APP-CRD",
        metric_id="token_call_error_pct",
        timestamps=timestamps,
        values=values,
        start=t0,
        end=timestamps[-1],
        expected_freq_hours=1,
        min_missing_consecutive=3,
    )
    assert len(gaps) == 1
    assert gaps[0].missing_points == 8

    # T-TMP-07: Single isolated spike vs sustained episode with recovery & recurrence
    daily = [
        DailyZPoint(day=t0 + timedelta(days=0), mean_z=0.3, max_abs_z=6.5, elevated_hours=1, n_hours=24),  # spike
        DailyZPoint(day=t0 + timedelta(days=1), mean_z=0.1, max_abs_z=1.0, elevated_hours=0, n_hours=24),
        DailyZPoint(day=t0 + timedelta(days=2), mean_z=3.5, max_abs_z=4.2, elevated_hours=20, n_hours=24),
        DailyZPoint(day=t0 + timedelta(days=3), mean_z=4.0, max_abs_z=5.0, elevated_hours=22, n_hours=24),
        DailyZPoint(day=t0 + timedelta(days=4), mean_z=0.4, max_abs_z=1.0, elevated_hours=0, n_hours=24),  # normal 1
        DailyZPoint(day=t0 + timedelta(days=5), mean_z=0.3, max_abs_z=1.0, elevated_hours=0, n_hours=24),  # normal 2 -> close
        DailyZPoint(day=t0 + timedelta(days=6), mean_z=4.2, max_abs_z=5.1, elevated_hours=22, n_hours=24),  # reopen
    ]
    eps = detect_anomaly_episodes(metric_id="m", entity_id="APP-MOB", daily_points=daily)
    assert len(eps) == 2
    assert eps[0].isolated_spike is True
    assert eps[1].isolated_spike is False
    assert eps[1].recurrence == 1
    assert eps[1].status == "OPEN"
