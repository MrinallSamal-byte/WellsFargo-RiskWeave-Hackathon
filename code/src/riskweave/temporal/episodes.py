"""Telemetry episode state machine (spike vs sustained episode + recurrence, PLAN.md §12)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Sequence

from riskweave.models.common import SourceType
from riskweave.models.records import Signal
from riskweave.models.temporal import EpisodeSummary
from riskweave.temporal.cusum import run_cusum


@dataclass
class DailyZPoint:
    day: datetime
    mean_z: float
    max_abs_z: float
    elevated_hours: int
    n_hours: int


@dataclass
class EpisodeRun:
    episode_id: str
    metric_id: str
    entity_id: str
    start: datetime
    end: datetime | None
    peak_z: float
    direction: str
    recurrence: int
    status: str  # OPEN | CLOSED
    isolated_spike: bool = False
    n_points: int = 0
    history_days: list[datetime] = field(default_factory=list)


def _episode_id(kind: str, key: str, entity_id: str, start: datetime) -> str:
    raw = f"{kind}|{key}|{entity_id}|{start.date().isoformat()}"
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return f"EP-{h}"


def detect_anomaly_episodes(
    *,
    metric_id: str,
    entity_id: str,
    daily_points: Sequence[DailyZPoint],
    direction: str = "up_is_bad",
    cusum_k: float = 0.5,
    cusum_h: float = 4.0,
    z_point: float = 2.0,
    z_spike: float = 6.0,
    close_normal_days: int = 2,
    reopen_window_days: int = 5,
) -> list[EpisodeRun]:
    """Pure state-machine detecting sustained episodes, isolated spikes, and recurrences."""
    if not daily_points:
        return []

    ordered = sorted(daily_points, key=lambda p: p.day)
    signed_z = [p.mean_z if direction == "up_is_bad" else -p.mean_z for p in ordered]

    episodes: list[EpisodeRun] = []
    active: EpisodeRun | None = None
    last_closed: EpisodeRun | None = None
    normal_streak = 0
    s_pos = 0.0

    for idx, pt in enumerate(ordered):
        bad_z = signed_z[idx]
        s_pos = max(0.0, s_pos + float(bad_z) - cusum_k)
        # Condition 1: CUSUM alarm on daily z
        cond_cusum = s_pos > cusum_h
        # Condition 2: >= 3 of last 5 daily points > z_point
        win_start = max(0, idx - 4)
        cond_persist = sum(1 for j in range(win_start, idx + 1) if signed_z[j] > z_point) >= 3
        # Condition 3: sustained elevated hours within the day (>= 4 hours > z_point and daily mean > z_point)
        cond_daily_shift = bad_z > z_point and pt.elevated_hours >= 4
        # Condition 4: isolated single-hour spike (|z| > z_spike) without daily sustained shift
        cond_spike = (pt.max_abs_z > z_spike) and not cond_daily_shift and not cond_cusum and not cond_persist

        is_anomalous = cond_cusum or cond_persist or cond_daily_shift

        if active is not None:
            if bad_z > z_point:
                normal_streak = 0
                active.end = pt.day + timedelta(hours=23, minutes=59)
                active.peak_z = max(active.peak_z, abs(bad_z), pt.max_abs_z)
                active.n_points += pt.n_hours
                active.history_days.append(pt.day)
            else:
                normal_streak += 1
                if normal_streak >= close_normal_days:
                    active.status = "CLOSED"
                    last_closed = active
                    active = None
                    normal_streak = 0
                    s_pos = 0.0
        else:
            if is_anomalous:
                normal_streak = 0
                # Check if reopening within reopen_window_days of last_closed
                if (
                    last_closed is not None
                    and last_closed.end is not None
                    and (pt.day - last_closed.end.replace(hour=0, minute=0, second=0, microsecond=0)).days <= reopen_window_days
                ):
                    active = last_closed
                    active.status = "OPEN"
                    active.recurrence += 1
                    active.end = pt.day + timedelta(hours=23, minutes=59)
                    active.peak_z = max(active.peak_z, abs(bad_z), pt.max_abs_z)
                    active.n_points += pt.n_hours
                    active.history_days.append(pt.day)
                else:
                    dir_label = "down" if direction == "down_is_bad" else "up"
                    ep_id = _episode_id("ANOMALY", metric_id, entity_id, pt.day)
                    active = EpisodeRun(
                        episode_id=ep_id,
                        metric_id=metric_id,
                        entity_id=entity_id,
                        start=pt.day,
                        end=pt.day + timedelta(hours=23, minutes=59),
                        peak_z=max(abs(bad_z), pt.max_abs_z),
                        direction=dir_label,
                        recurrence=0,
                        status="OPEN",
                        isolated_spike=False,
                        n_points=pt.n_hours,
                        history_days=[pt.day],
                    )
                    episodes.append(active)
            elif cond_spike:
                ep_id = _episode_id("SPIKE", metric_id, entity_id, pt.day)
                episodes.append(
                    EpisodeRun(
                        episode_id=ep_id,
                        metric_id=metric_id,
                        entity_id=entity_id,
                        start=pt.day,
                        end=pt.day + timedelta(hours=1),
                        peak_z=pt.max_abs_z,
                        direction="up" if pt.mean_z >= 0 else "down",
                        recurrence=0,
                        status="CLOSED",
                        isolated_spike=True,
                        n_points=1,
                        history_days=[pt.day],
                    )
                )

    return episodes


def episode_to_signal(ep: EpisodeRun, *, available_at: datetime) -> Signal:
    """Convert an EpisodeRun into a canonical ANOMALY_EPISODE Signal."""
    sev = min(1.0, ep.peak_z / 5.0)
    flags = ["src_sys:temporal"]
    if ep.isolated_spike:
        sev = round(sev * 0.3, 4)
        flags.append("ISOLATED_SPIKE")
    if ep.recurrence > 0:
        flags.append("RECURRENT_EPISODE")

    rec_str = f" (recurrence x{ep.recurrence})" if ep.recurrence > 0 else ""
    kind_str = "Isolated spike" if ep.isolated_spike else "Sustained anomaly episode"
    title = f"{kind_str}: {ep.metric_id} on {ep.entity_id}{rec_str}"
    desc = (
        f"{kind_str} for metric {ep.metric_id} on {ep.entity_id}; "
        f"peak_z={ep.peak_z:.2f}, direction={ep.direction}, recurrence={ep.recurrence}, status={ep.status}."
    )
    end_dt = ep.end or (ep.start + timedelta(hours=23, minutes=59))
    avail = max(available_at, ep.start)

    return Signal(
        signal_id=f"SIG-{ep.episode_id.lower()}",
        source_type=SourceType.ANOMALY_EPISODE,
        source_record_id=ep.episode_id,
        version=1 + ep.recurrence,
        title=title,
        description=desc,
        category=ep.metric_id,
        severity_raw=f"z={ep.peak_z:.2f}",
        severity=round(min(1.0, max(0.05, sev)), 4),
        status=ep.status,
        event_time=ep.start,
        event_end=end_dt,
        available_at=avail,
        entity_refs={"application": [ep.entity_id], "metric": [ep.metric_id]},
        metrics={
            "peak_z": round(ep.peak_z, 3),
            "recurrence": float(ep.recurrence),
            "n_points": float(ep.n_points),
        },
        flags=flags,
        retracted=False,
    )


def episode_to_summary(ep: EpisodeRun) -> EpisodeSummary:
    return EpisodeSummary(
        episode_id=ep.episode_id,
        kind="ANOMALY",
        metric_or_key=ep.metric_id,
        entity_id=ep.entity_id,
        start=ep.start,
        end=ep.end,
        peak_z=round(ep.peak_z, 3),
        direction=ep.direction,
        recurrence=ep.recurrence,
        status="OPEN" if ep.status == "OPEN" else "CLOSED",
    )
