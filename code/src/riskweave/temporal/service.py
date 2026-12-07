"""TemporalService orchestrating baselines, episodes, bursts, gaps, and series views (AGENTS.md §5)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from riskweave.db.repositories import EpisodeRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.models.common import EntityType, SourceType, ensure_utc
from riskweave.models.records import Signal
from riskweave.models.temporal import (
    BaselineBandPoint,
    DataGap,
    SeriesView,
    TemporalResult,
)
from riskweave.temporal.baseline import compute_baseline, compute_day_z_fast, robust_z
from riskweave.temporal.bursts import (
    NO_APPLICATION,
    burst_to_signal,
    burst_to_summary,
    detect_poisson_bursts,
    merge_burst_episodes,
)
from riskweave.temporal.episodes import DailyZPoint, detect_anomaly_episodes, episode_to_signal, episode_to_summary
from riskweave.temporal.gaps import detect_gaps


class TemporalRepos:
    """Repository bundle for TemporalService."""

    def __init__(
        self,
        *,
        timeseries: TimeseriesRepo,
        signal: SignalRepo,
        episode: EpisodeRepo,
        reference: ReferenceRepo,
    ) -> None:
        self.timeseries = timeseries
        self.signal = signal
        self.episode = episode
        self.reference = reference


class TemporalService:
    """Computes telemetry/discrete episodes, gaps, and baseline views per tick."""

    def __init__(self, repos: TemporalRepos, audit: Any, rules: dict[str, Any]) -> None:
        self.repos = repos
        self.audit = audit
        self.rules = rules
        self._metric_specs: dict[tuple[str, str], dict[str, Any]] | None = None
        self._daily_z_cache: dict[tuple[str, str, datetime], tuple[int, DailyZPoint | None]] = {}
        self._series_gaps_14d: dict[tuple[str, str], list[DataGap]] = {}

    def _get_metric_specs(self) -> dict[tuple[str, str], dict[str, Any]]:
        if self._metric_specs is None:
            specs: dict[tuple[str, str], dict[str, Any]] = {}
            for app in self.repos.reference.list_all(EntityType.APPLICATION):
                for m in app.attributes.get("metrics", []):
                    specs[(app.entity_id, m["metric_id"])] = m
            self._metric_specs = specs
        return self._metric_specs

    def refresh_cache(self) -> None:
        self._metric_specs = None
        self._daily_z_cache.clear()
        self._series_gaps_14d.clear()

    def update(self, touched_series: set[tuple[str, str]], sim_now: datetime) -> TemporalResult:
        """Update anomaly episodes for touched series and burst episodes up to sim_now."""
        utc_now = ensure_utc(sim_now)
        win_cfg = self.rules.get("windows", {})
        tmp_cfg = self.rules.get("temporal", {})
        baseline_days = int(win_cfg.get("baseline_days", 14))
        min_points = int(tmp_cfg.get("min_points_hourly", 48))
        z_point = float(tmp_cfg.get("z_point", 2.0))
        z_spike = float(tmp_cfg.get("z_spike", 6.0))
        cusum_k = float(tmp_cfg.get("cusum_k", 0.5))
        cusum_h = float(tmp_cfg.get("cusum_h", 4.0))
        close_normal_days = int(tmp_cfg.get("episode_close_normal_days", 2))
        reopen_days = int(tmp_cfg.get("episode_reopen_days", 5))
        min_gap_pts = int(tmp_cfg.get("gap_min_missing_hourly", 3))

        opened: list[Signal] = []
        extended: list[Signal] = []
        closed: list[Signal] = []
        all_gaps: list[DataGap] = []

        specs = self._get_metric_specs()
        existing_eps = {ep.episode_id: ep for ep in self.repos.episode.list_all()}

        for metric_id, entity_id in sorted(touched_series):
            pts = self.repos.timeseries.fetch_raw_pairs(metric_id, entity_id, available_until=utc_now)
            if not pts:
                continue
            spec = specs.get((entity_id, metric_id), {})
            direction = str(spec.get("direction", "up_is_bad"))
            min_mad = float(spec.get("min_mad", 0.01))

            timestamps = [p[0] for p in pts]
            values = [p[1] for p in pts]

            # Gaps in the trailing 14 days (cached per series for DetectionEngine); emit trailing 7 days
            gap_start_14 = max(timestamps[0], utc_now - timedelta(days=14))
            gap_start_7 = max(timestamps[0], utc_now - timedelta(days=7))
            series_gaps_14 = detect_gaps(
                entity_id=entity_id,
                metric_id=metric_id,
                timestamps=timestamps,
                values=values,
                start=gap_start_14,
                end=utc_now - timedelta(hours=1),
                expected_freq_hours=1,
                min_missing_consecutive=max(6, min_gap_pts),
            )
            self._series_gaps_14d[(entity_id, metric_id)] = series_gaps_14
            all_gaps.extend(g for g in series_gaps_14 if g.end >= gap_start_7)

            # Group hourly points by calendar day with pre-extracted fast arrays for baseline evaluation
            n_pts = len(timestamps)
            epoch_hours: list[int] = [int(t.timestamp()) // 3600 for t in timestamps]
            is_wknds: list[bool] = [t.weekday() >= 5 for t in timestamps]
            hours_day: list[int] = [t.hour for t in timestamps]
            by_day_idx: dict[datetime, list[int]] = defaultdict(list)
            for idx, (ts, val) in enumerate(zip(timestamps, values)):
                if val is None or val != val:
                    continue
                day_key = ts.replace(hour=0, minute=0, second=0, microsecond=0)
                by_day_idx[day_key].append(idx)

            daily_z: list[DailyZPoint] = []
            latest_day_cutoff = utc_now - timedelta(hours=24)
            for day_dt in sorted(by_day_idx.keys()):
                cache_key = (metric_id, entity_id, day_dt)
                day_indices = by_day_idx[day_dt]
                n_raw_day = len(day_indices)
                if cache_key in self._daily_z_cache and day_dt <= latest_day_cutoff:
                    cached_len, cached_dz = self._daily_z_cache[cache_key]
                    if cached_len == n_raw_day:
                        if cached_dz is not None:
                            daily_z.append(cached_dz)
                        continue
                z_list = compute_day_z_fast(
                    epoch_hours,
                    values,
                    is_wknds,
                    hours_day,
                    day_indices,
                    baseline_days=baseline_days,
                    min_points=min_points,
                    min_mad=min_mad,
                )
                if not z_list:
                    if day_dt <= latest_day_cutoff:
                        self._daily_z_cache[cache_key] = (n_raw_day, None)
                    continue
                bad_list = [z if direction == "up_is_bad" else -z for z in z_list]
                elevated_cnt = sum(1 for bz in bad_list if bz > z_point)
                dz = DailyZPoint(
                    day=day_dt,
                    mean_z=float(sum(z_list) / len(z_list)),
                    max_abs_z=float(max(abs(z) for z in z_list)),
                    elevated_hours=elevated_cnt,
                    n_hours=len(z_list),
                )
                if day_dt <= latest_day_cutoff:
                    self._daily_z_cache[cache_key] = (n_raw_day, dz)
                daily_z.append(dz)

            ep_runs = detect_anomaly_episodes(
                metric_id=metric_id,
                entity_id=entity_id,
                daily_points=daily_z,
                direction=direction,
                cusum_k=cusum_k,
                cusum_h=cusum_h,
                z_point=z_point,
                z_spike=z_spike,
                close_normal_days=close_normal_days,
                reopen_window_days=reopen_days,
            )

            for run in ep_runs:
                # Only persist/emit episodes that started or changed up to utc_now
                summary = episode_to_summary(run)
                prev = existing_eps.get(run.episode_id)
                if prev is None:
                    self.repos.episode.upsert(summary)
                    sig = episode_to_signal(run, available_at=utc_now)
                    self.repos.signal.upsert(sig)
                    opened.append(sig)
                    self.audit.append(
                        "EPISODE_OPENED",
                        object_type="episode",
                        object_id=run.episode_id,
                        payload={"metric_id": metric_id, "entity_id": entity_id, "peak_z": run.peak_z},
                        sim_time=utc_now,
                    )
                elif (
                    prev.status != summary.status
                    or prev.end != summary.end
                    or prev.recurrence != summary.recurrence
                ):
                    self.repos.episode.upsert(summary)
                    sig = episode_to_signal(run, available_at=utc_now)
                    self.repos.signal.upsert(sig)
                    if summary.status == "CLOSED" and prev.status == "OPEN":
                        closed.append(sig)
                        self.audit.append(
                            "EPISODE_CLOSED",
                            object_type="episode",
                            object_id=run.episode_id,
                            payload={"metric_id": metric_id, "entity_id": entity_id},
                            sim_time=utc_now,
                        )
                    else:
                        extended.append(sig)

        # Discrete burst detection for SECURITY_ALERT & COMPLAINT
        self._update_bursts(utc_now, existing_eps, opened, extended, closed)

        return TemporalResult(opened=opened, extended=extended, closed=closed, gaps=all_gaps)

    def _update_bursts(
        self,
        utc_now: datetime,
        existing_eps: dict[str, Any],
        opened: list[Signal],
        extended: list[Signal],
        closed: list[Signal],
    ) -> None:
        tmp_cfg = self.rules.get("temporal", {})
        win_cfg = self.rules.get("windows", {})
        burst_p = float(tmp_cfg.get("burst_p", 0.01))
        burst_min = int(tmp_cfg.get("burst_min", 3))
        burst_floor = float(tmp_cfg.get("burst_floor_rate", 0.5))
        baseline_days = int(win_cfg.get("baseline_days", 14))
        min_days = int(tmp_cfg.get("min_days", 7))

        # Lookback 35 days of signals to compute 14d trailing baselines accurately
        lookback_start = utc_now - timedelta(days=35)
        for st in (SourceType.SECURITY_ALERT, SourceType.COMPLAINT):
            sigs = self.repos.signal.list_window(
                start=lookback_start,
                end=utc_now,
                available_until=utc_now,
                source_type=st,
            )
            if not sigs:
                continue

            # Group by (entity_id, category/key) and calendar day
            grouped_days: dict[tuple[str, str], dict[datetime, int]] = defaultdict(lambda: defaultdict(int))
            min_day = min(s.event_time.replace(hour=0, minute=0, second=0, microsecond=0) for s in sigs)
            max_day = utc_now.replace(hour=0, minute=0, second=0, microsecond=0)

            for s in sigs:
                if s.retracted:
                    continue
                apps = s.entity_refs.get("application", [])
                ent = apps[0] if apps else NO_APPLICATION
                key = s.category or str(st)
                day_dt = s.event_time.replace(hour=0, minute=0, second=0, microsecond=0)
                grouped_days[(ent, key)][day_dt] += 1

            all_days: list[datetime] = []
            cur = min_day
            while cur <= max_day:
                all_days.append(cur)
                cur += timedelta(days=1)

            for (ent, key), counts_map in sorted(grouped_days.items()):
                daily_counts = [(d, counts_map.get(d, 0)) for d in all_days]
                day_res = detect_poisson_bursts(
                    daily_counts,
                    baseline_days=baseline_days,
                    floor_rate=burst_floor,
                    p_threshold=burst_p,
                    min_count=burst_min,
                    min_history_days=min_days,
                )
                runs = merge_burst_episodes(
                    source_type=st,
                    key=key,
                    entity_id=ent,
                    day_results=day_res,
                    latest_tick=utc_now,
                )
                for run in runs:
                    summary = burst_to_summary(run)
                    prev = existing_eps.get(run.episode_id)
                    if prev is None:
                        self.repos.episode.upsert(summary)
                        sig = burst_to_signal(run, available_at=utc_now)
                        self.repos.signal.upsert(sig)
                        opened.append(sig)
                        self.audit.append(
                            "EPISODE_OPENED",
                            object_type="episode",
                            object_id=run.episode_id,
                            payload={"kind": "BURST", "key": key, "entity_id": ent, "peak_ratio": run.peak_ratio},
                            sim_time=utc_now,
                        )
                    elif prev.status != summary.status or prev.end != summary.end:
                        self.repos.episode.upsert(summary)
                        sig = burst_to_signal(run, available_at=utc_now)
                        self.repos.signal.upsert(sig)
                        if summary.status == "CLOSED" and prev.status == "OPEN":
                            closed.append(sig)
                        else:
                            extended.append(sig)

    def cached_gaps(
        self,
        entity_ids: list[str],
        start: datetime,
        end: datetime,
    ) -> list[DataGap]:
        """Return trailing gaps using per-tick cached gap results, falling back on cache misses."""
        utc_start = ensure_utc(start)
        utc_end = ensure_utc(end)
        specs = self._get_metric_specs()
        out: list[DataGap] = []
        missing_eids: list[str] = []
        for eid in sorted(set(entity_ids)):
            candidate_metrics = [mid for (app, mid) in sorted(specs.keys()) if app == eid]
            for mid in candidate_metrics:
                key = (eid, mid)
                if key in self._series_gaps_14d:
                    for g in self._series_gaps_14d[key]:
                        if g.end >= utc_start and g.start <= utc_end:
                            out.append(g)
                else:
                    missing_eids.append(eid)
                    break
        if missing_eids:
            out.extend(self.gaps(missing_eids, None, utc_start, utc_end))
        return out

    def gaps(
        self,
        entity_ids: list[str],
        metric_ids: list[str] | None,
        start: datetime,
        end: datetime,
    ) -> list[DataGap]:
        """Return all telemetry missing-point intervals for the requested entities/metrics."""
        utc_start = ensure_utc(start)
        utc_end = ensure_utc(end)
        min_gap = int(self.rules.get("temporal", {}).get("gap_min_missing_hourly", 3))
        specs = self._get_metric_specs()
        out: list[DataGap] = []
        for eid in sorted(set(entity_ids)):
            candidate_metrics = metric_ids or [mid for (app, mid) in sorted(specs.keys()) if app == eid]
            for mid in candidate_metrics:
                pts = self.repos.timeseries.fetch_raw_pairs(
                    mid, eid, start=utc_start, end=utc_end, available_until=utc_end
                )
                if not pts:
                    continue
                eff_start = max(utc_start, pts[0][0])
                out.extend(
                    detect_gaps(
                        entity_id=eid,
                        metric_id=mid,
                        timestamps=[p[0] for p in pts],
                        values=[p[1] for p in pts],
                        start=eff_start,
                        end=utc_end,
                        expected_freq_hours=1,
                        min_missing_consecutive=max(6, min_gap),
                    )
                )
        return out

    def series_view(
        self,
        metric_id: str,
        entity_id: str,
        start: datetime,
        end: datetime,
    ) -> SeriesView:
        """Build full SeriesView (points, baseline bands, episodes, gaps) for GET /api/timeseries."""
        utc_start = ensure_utc(start)
        utc_end = ensure_utc(end)
        all_pts = self.repos.timeseries.fetch_series(metric_id, entity_id, available_until=utc_end)
        specs = self._get_metric_specs()
        spec = specs.get((entity_id, metric_id), {})
        min_mad = float(spec.get("min_mad", 0.01))
        unit = pts_unit(all_pts, str(spec.get("unit", "")))

        baseline_days = int(self.rules.get("windows", {}).get("baseline_days", 14))
        min_points = int(self.rules.get("temporal", {}).get("min_points_hourly", 48))
        timestamps = [p.ts for p in all_pts]
        values = [p.value for p in all_pts]

        band_points: list[BaselineBandPoint] = []
        for pt in all_pts:
            if pt.ts < utc_start or pt.ts > utc_end:
                continue
            b = compute_baseline(
                timestamps,
                values,
                pt.ts,
                baseline_days=baseline_days,
                min_points=min_points,
                min_mad=min_mad,
                is_hourly=True,
            )
            z = robust_z(pt.value, b) if (b is not None and pt.value is not None and not np.isnan(pt.value)) else None
            upper = b.median + 2.0 * 1.4826 * b.effective_mad if b is not None else None
            lower = b.median - 2.0 * 1.4826 * b.effective_mad if b is not None else None
            band_points.append(
                BaselineBandPoint(
                    ts=pt.ts,
                    value=None if (pt.value is None or np.isnan(pt.value)) else float(pt.value),
                    median=round(b.median, 4) if b is not None else None,
                    mad=round(b.effective_mad, 4) if b is not None else None,
                    upper=round(upper, 4) if upper is not None else None,
                    lower=round(lower, 4) if lower is not None else None,
                    z=round(z, 3) if z is not None else None,
                )
            )

        eps = [
            e
            for e in self.repos.episode.list_for_series("ANOMALY", metric_id, entity_id)
            if e.start <= utc_end and (e.end is None or e.end >= utc_start)
        ]
        found_gaps = self.gaps([entity_id], [metric_id], utc_start, utc_end)
        return SeriesView(
            metric_id=metric_id,
            entity_id=entity_id,
            unit=unit,
            points=band_points,
            episodes=eps,
            gaps=found_gaps,
        )


def pts_unit(pts: list[Any], fallback: str) -> str:
    for p in pts:
        if p.unit:
            return str(p.unit)
    return fallback
