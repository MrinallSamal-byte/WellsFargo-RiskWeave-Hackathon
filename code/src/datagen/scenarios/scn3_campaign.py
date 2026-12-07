"""SCN-3: No material emergence (decoy) — Festive cashback campaign D44–D50 (PLAN.md §9.4)."""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from datagen.context import DataGenContext, day_dt, iso_z

_CAMPAIGN_COMPLAINTS = [
    "Cashback promo reward not credited yet for festive week transfer.",
    "Festive cashback banner did not show bonus credit after checkout.",
    "Promo cashback points pending since yesterday's festive purchase.",
    "Cashback not credited to wallet after promotional P2P transfer.",
    "Promotional rebate for festive cashback week hasn't posted.",
]


def apply(ctx: DataGenContext) -> int:
    """Apply SCN-3 decoy campaign records; returns shift applied."""
    shift = int(ctx.rng.integers(-ctx.jitter_days, ctx.jitter_days + 1)) if ctx.jitter_days > 0 else 0
    off = int(ctx.scenario_offsets.get("SCN-3", 0))
    ctx.scenario_shifts["SCN-3"] = shift + off

    def d(day_num: int) -> int:
        return max(42 + off, min(min(55 + off, ctx.num_days), day_num + shift + off))

    # D43: BUSINESS_EVENT campaign "Festive cashback week", D44-D50, expected_volume_uplift_pct=60
    ev_start = day_dt(d(44), hour=0)
    ev_end = day_dt(d(50), hour=23, minute=59)
    ctx.business_events.append({
        "event_id": "",
        "start_time": iso_z(ev_start),
        "end_time": iso_z(ev_end),
        "reported_at": iso_z(day_dt(d(43), hour=9)),
        "event_type": "campaign",
        "title": "Festive cashback week promotional campaign",
        "description": "Planned promotional cashback week driving elevated volume across payments and marketing.",
        "app_ids": "APP-PGW;APP-CRD;APP-P2P;APP-MKT",
        "expected_volume_uplift_pct": 60,
        "source": "Marketing Ops",
    })

    # D44-D50: TELEMETRY request_count +60%, latency +18% (well below amber), db_pool <= 58%
    for dn in range(44, 51):
        s_hr = (d(dn) - 1) * 24
        e_hr = d(dn) * 24
        for aid in ("APP-PGW", "APP-CRD", "APP-P2P", "APP-MKT"):
            if (aid, "request_count") in ctx.telemetry:
                ctx.telemetry[(aid, "request_count")]["values"][s_hr:e_hr] *= 1.60
            if (aid, "latency_p95_ms") in ctx.telemetry:
                ctx.telemetry[(aid, "latency_p95_ms")]["values"][s_hr:e_hr] *= 1.18
        if ("APP-PGW", "db_pool_utilization_pct") in ctx.telemetry:
            ctx.telemetry[("APP-PGW", "db_pool_utilization_pct")]["values"][s_hr:e_hr] = np.clip(
                54.0 + ctx.rng.normal(0.0, 2.5, size=24), 40.0, 60.0
            )

    # D44-D50: COMPLAINT cashback not credited 6-10/day (Promotions), plus 2 transaction declined on D45
    for dn in range(44, 51):
        n_c = 6 + (dn % 5)
        for i in range(n_c):
            rec = day_dt(d(dn), hour=9 + (i % 12), minute=(i * 13) % 60)
            ctx.complaints.append({
                "complaint_id": "",
                "received_at": iso_z(rec),
                "reported_at": iso_z(rec + timedelta(minutes=30)),
                "channel": "app",
                "product": "Promotions",
                "category": "Rewards",
                "text": ctx.pick(_CAMPAIGN_COMPLAINTS),
                "app_id": "APP-MKT",
                "resolution_status": "Open" if dn < 49 else "Resolved",
                "resolution_code": "",
            })

    for i in range(2):
        rec = day_dt(d(45), hour=14 + i)
        ctx.complaints.append({
            "complaint_id": "",
            "received_at": iso_z(rec),
            "reported_at": iso_z(rec + timedelta(minutes=25)),
            "channel": "app",
            "product": "Card",
            "category": "Card Services",
            "text": "Transaction declined during promo checkout; customer retried successfully.",
            "app_id": "APP-CRD",
            "resolution_status": "Resolved",
            "resolution_code": "NO_FAULT_FOUND",
        })

    # D45: INCIDENT Sev4 APP-MKT campaign email images broken
    inc45 = day_dt(d(45), hour=11)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc45),
        "end_time": iso_z(inc45 + timedelta(minutes=40)),
        "reported_at": iso_z(inc45 + timedelta(minutes=20)),
        "title": "Campaign email images broken in promotional blast",
        "description": "CDN path typo in festive cashback email footer images.",
        "severity": "Sev4",
        "status": "Resolved",
        "app_ids": "APP-MKT",
        "vendor_ids": "",
        "customers_affected": 0,
        "root_cause_category": "Content Config",
        "linked_change_id": "",
    })

    # D46: SECURITY_ALERT slight promo scraper / low card_testing, DEFECT P4 banner layout
    for i in range(3):
        det = day_dt(d(46), hour=13 + i)
        ctx.security_alerts.append({
            "alert_id": "",
            "detected_at": iso_z(det),
            "reported_at": iso_z(det + timedelta(minutes=15)),
            "alert_type": "bot_traffic",
            "severity": "Low",
            "app_id": "APP-MKT",
            "src_asn": 64580,
            "src_ip_range": "203.0.113.90/32",
            "count_events": 85,
            "status": "Closed",
            "analyst_note": "Promo scraper bots looking for cashback coupon pages; blocked cleanly.",
        })
    def46 = day_dt(d(46), hour=10)
    ctx.defects.append({
        "defect_id": "",
        "created_at": iso_z(def46),
        "reported_at": iso_z(def46 + timedelta(hours=1)),
        "app_id": "APP-MKT",
        "component": "promo-banner",
        "title": "Festive cashback banner wraps on small mobile viewports",
        "description": "Minor UI alignment defect on promotional landing modal.",
        "priority": "P4",
        "status": "Open",
        "fixed_in_change_id": "",
    })

    # D47: CONTROL_TEST CTL-CAP-01 Effective during campaign
    ct47 = day_dt(d(47), hour=16)
    ctx.control_tests.append({
        "test_id": "",
        "control_id": "CTL-CAP-01",
        "test_date": iso_z(ct47),
        "reported_at": iso_z(ct47 + timedelta(hours=2)),
        "period_start": iso_z(day_dt(d(44), hour=0)),
        "period_end": iso_z(day_dt(d(47), hour=12)),
        "result": "Effective",
        "sample_size": 25,
        "exceptions": 0,
        "tester_notes": "Autoscaling handled +60% festive cashback campaign uplift smoothly.",
    })

    # D48: KRI-02 backlog 41 (green but slightly higher)
    target_prefix = day_dt(d(48), hour=0).strftime("%Y-%m-%d")
    for obs in ctx.kri_observations:
        if obs["kri_id"] == "KRI-02" and obs["period_end"].startswith(target_prefix):
            obs["value"] = 41.0
            obs["rag"] = "Green"
            obs["commentary"] = "Alert queue elevated during festive promo but still within SLA."
            break

    return shift
