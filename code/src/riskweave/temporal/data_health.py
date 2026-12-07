"""Feed-level data health, freshness, latency, and silence monitor (RW-05)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from riskweave.db.repositories import RawRepo, SignalRepo, TimeseriesRepo
from riskweave.models.common import ensure_utc


def compute_data_health(
    *,
    raw_repo: RawRepo,
    signal_repo: SignalRepo,
    timeseries_repo: TimeseriesRepo,
    as_of: datetime,
    rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute per-feed freshness, volume z-score, delay latency p50/p95, quarantine, and status."""
    utc_now = ensure_utc(as_of)
    dh_cfg = (rules or {}).get("data_health", {})
    silence_factor = float(dh_cfg.get("silence_factor", 3.0))
    vol_z_thresh = float(dh_cfg.get("volume_z", 3.0))

    sigs = signal_repo.list_window(end=utc_now, available_until=utc_now)
    quarantined = raw_repo.list_quarantined(limit=500)

    by_feed: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for s in sigs:
        if str(s.source_type) in {"ANOMALY_EPISODE", "BURST_EPISODE"}:
            continue  # summaries the pipeline derives itself, not feeds that can be late or silent
        src_sys = next((f.split(":", 1)[1] for f in s.flags if f.startswith("src_sys:")), "default")
        by_feed[(src_sys, str(s.source_type))].append(s)

    quar_by_feed: dict[tuple[str, str], int] = defaultdict(int)
    for q in quarantined:
        if q.ingested_tick <= utc_now:
            quar_by_feed[(q.source_system or "default", str(q.source_type))] += 1

    feeds_out: list[dict[str, Any]] = []
    any_unhealthy = False

    for (src_sys, stype), items in sorted(by_feed.items()):
        items.sort(key=lambda x: x.available_at)
        last_avail = items[-1].available_at
        freshness_h = round(max(0.0, (utc_now - last_avail).total_seconds() / 3600.0), 2)

        # Cadence estimated via median inter-arrival hours
        inter_h = [
            max(1.0, (items[i].available_at - items[i - 1].available_at).total_seconds() / 3600.0)
            for i in range(1, len(items))
        ]
        cadence_h = float(np.median(inter_h)) if inter_h else 24.0
        # Sparse feeds (issues, loss events, business events) arrive in clusters: the median gap inside a cluster is
        # short, so the median alone called them silent between clusters. Use the average gap over the whole observed
        # span when it is longer, so "silent" means quieter than this feed has ever been on average.
        if len(items) > 1:
            span_h = (items[-1].available_at - items[0].available_at).total_seconds() / 3600.0
            cadence_h = max(cadence_h, span_h / (len(items) - 1))
        cadence_h = max(cadence_h, 24.0) if "KRI" not in stype and "ALERT" not in stype else max(cadence_h, 12.0)

        # Latency (available_at - event_time)
        lats_h = sorted(max(0.0, (it.available_at - it.event_time).total_seconds() / 3600.0) for it in items)
        p50 = round(float(np.percentile(lats_h, 50)), 2) if lats_h else 0.0
        p95 = round(float(np.percentile(lats_h, 95)), 2) if lats_h else 0.0

        # Trailing 24h buckets over last 14 days so midnight ticks compare completed 24h windows
        buckets = [0] * 14
        for it in items:
            age_h = (utc_now - it.available_at).total_seconds() / 3600.0
            if 0.0 <= age_h < 14 * 24.0:
                b_idx = min(13, int(age_h // 24.0))
                buckets[b_idx] += 1
        today_cnt = buckets[0]
        hist_vals = [float(v) for v in buckets[1:]]
        mean_v = float(np.mean(hist_vals)) if hist_vals else 0.0
        std_v = float(np.std(hist_vals)) if len(hist_vals) > 1 else 1.0
        # Counts are roughly Poisson, so the spread is at least about sqrt(mean + 1). Without this floor one record on
        # a feed that averages 0.1 a day scored as a 2-sigma "unusual" day.
        vol_z = round((today_cnt - mean_v) / max(std_v, 0.5, float(np.sqrt(mean_v + 1.0))), 2)

        q_cnt = quar_by_feed.get((src_sys, stype), 0)
        unres_cnt = sum(1 for it in items if "UNRESOLVED_ENTITY" in it.flags)
        late_cnt = sum(1 for it in items if "LATE_ARRIVAL" in it.flags)
        unk_sev_cnt = sum(1 for it in items if "UNKNOWN_SEVERITY" in it.flags)
        pii_cnt = sum(1 for it in items if "PII_MASKED" in it.flags)
        dup_cnt = sum(1 for it in items if "NEAR_DUPLICATE_COMPLAINT" in it.flags)
        ret_cnt = sum(1 for it in items if it.retracted)

        if freshness_h > cadence_h * silence_factor and len(items) >= 3:
            status = "SILENT"
            any_unhealthy = True
        elif p95 > 48.0 or abs(vol_z) > vol_z_thresh or q_cnt > 0:
            status = "DEGRADED"
            if abs(vol_z) > vol_z_thresh or q_cnt >= 3:
                any_unhealthy = True
        else:
            status = "HEALTHY"

        feeds_out.append(
            {
                "feed": f"{src_sys}:{stype}",
                "source_system": src_sys,
                "source_type": stype,
                "status": status,
                "total_signals": len(items),
                "last_available_at": last_avail.isoformat().replace("+00:00", "Z"),
                "freshness_hours": freshness_h,
                "expected_cadence_hours": round(cadence_h, 1),
                "latency_p50_hours": p50,
                "latency_p95_hours": p95,
                "volume_z": vol_z,
                "quarantined_count": q_cnt,
                "unresolved_count": unres_cnt,
                "late_count": late_cnt,
                "unknown_severity_count": unk_sev_cnt,
                "pii_masked_count": pii_cnt,
                "near_duplicate_count": dup_cnt,
                "retracted_count": ret_cnt,
            }
        )

    total_feed_sigs = sum(f["total_signals"] for f in feeds_out)
    total_unres = sum(f["unresolved_count"] for f in feeds_out)
    total_late = sum(f["late_count"] for f in feeds_out)
    total_unk_sev = sum(f["unknown_severity_count"] for f in feeds_out)
    total_pii = sum(f["pii_masked_count"] for f in feeds_out)
    total_dup = sum(f["near_duplicate_count"] for f in feeds_out)
    total_q = len(quarantined)
    total_attempted = total_feed_sigs + total_q
    clean_count = sum(
        1
        for it in sigs
        if str(it.source_type) not in {"ANOMALY_EPISODE", "BURST_EPISODE"}
        and not any(f in {"UNRESOLVED_ENTITY", "UNKNOWN_SEVERITY", "LATE_ARRIVAL"} for f in it.flags)
    )
    clean_rate_pct = round((clean_count / total_attempted) * 100.0, 1) if total_attempted else 100.0

    return {
        "as_of": utc_now.isoformat().replace("+00:00", "Z"),
        "overall_status": "DEGRADED" if any_unhealthy else "HEALTHY",
        "telemetry_series_count": len(timeseries_repo.list_series_keys()),
        "total_quarantined": total_q,
        "quality_summary": {
            "total_accepted": total_feed_sigs,
            "total_quarantined": total_q,
            "clean_rate_pct": clean_rate_pct,
            "unresolved_count": total_unres,
            "late_count": total_late,
            "unknown_severity_count": total_unk_sev,
            "pii_masked_count": total_pii,
            "near_duplicate_count": total_dup,
        },
        "feeds": feeds_out,
    }
