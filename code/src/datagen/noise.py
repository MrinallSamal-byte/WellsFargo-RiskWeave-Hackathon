"""Isolated anomalies and false leads NL-1..NL-7 (PLAN.md §9.3, §36.2 RW-05)."""

from __future__ import annotations

from datetime import timedelta

from datagen.context import DataGenContext, day_dt, iso_z


def apply_false_leads(ctx: DataGenContext) -> None:
    """Apply NL-1..NL-7 non-emergence decoys and feed-silence test cases."""
    # NL-1 (D12): single complaint "unrecognised P2P transfer" resolved as FAMILY_MEMBER
    ev1 = day_dt(12, hour=14, minute=15)
    ctx.complaints.append({
        "complaint_id": "",
        "received_at": iso_z(ev1),
        "reported_at": iso_z(ev1 + timedelta(hours=1)),
        "channel": "phone",
        "product": "P2P",
        "category": "Transfers",
        "text": "Customer reported unrecognised P2P transfer; confirmed spouse used shared tablet.",
        "app_id": "APP-P2P",
        "resolution_status": "Resolved",
        "resolution_code": "FAMILY_MEMBER",
    })

    # NL-2 (D17): APP-WEB latency spike for 1 single hour (z ~ 6), nothing else
    key_web_lat = ("APP-WEB", "latency_p95_ms")
    if key_web_lat in ctx.telemetry:
        hr_idx = (17 - 1) * 24 + 13
        ctx.telemetry[key_web_lat]["values"][hr_idx] = 240.0  # baseline mean 110, std 14 -> z > 6

    # NL-3 (D27): bot_traffic burst x8 for 3h on APP-WEB, WAF blocked, Sev4 auto-closed
    for h in (11, 12, 13):
        for _ in range(8):
            det = day_dt(27, hour=h, minute=int(ctx.rng.integers(0, 59)))
            ctx.security_alerts.append({
                "alert_id": "",
                "detected_at": iso_z(det),
                "reported_at": iso_z(det + timedelta(minutes=15)),
                "alert_type": "bot_traffic",
                "severity": "Med",
                "app_id": "APP-WEB",
                "src_asn": 64599,
                "src_ip_range": "203.0.113.44/32",
                "count_events": 450,
                "status": "Closed",
                "analyst_note": "WAF rate limit blocked bot flood; mitigated, zero customer impact.",
            })
    inc3 = day_dt(27, hour=11, minute=15)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc3),
        "end_time": iso_z(inc3 + timedelta(minutes=35)),
        "reported_at": iso_z(inc3 + timedelta(minutes=45)),
        "title": "Brief WAF bot flood blocked on web ingress",
        "description": "Automated scraper spike blocked by edge WAF rules; no service impact.",
        "severity": "Sev4",
        "status": "Closed",
        "app_ids": "APP-WEB",
        "vendor_ids": "",
        "customers_affected": 0,
        "root_cause_category": "External Bot",
        "linked_change_id": "",
    })

    # NL-4 (D9 & D47): single Sev3 incidents on APP-NTF email delays, resolved same day
    for d in (9, 47):
        st = day_dt(d, hour=10, minute=20)
        ctx.incidents.append({
            "incident_id": "",
            "version": 1,
            "start_time": iso_z(st),
            "end_time": iso_z(st + timedelta(hours=2)),
            "reported_at": iso_z(st + timedelta(minutes=40)),
            "title": "Email notification queue delay on APP-NTF",
            "description": "SMTP relay queue backed up for promotional digests; drained same day.",
            "severity": "Sev3",
            "status": "Resolved",
            "app_ids": "APP-NTF",
            "vendor_ids": "",
            "customers_affected": 120,
            "root_cause_category": "Queue Backlog",
            "linked_change_id": "",
        })

    # NL-5: 1 in 20 random changes followed by unrelated Sev4 on a different app within 24h
    # Pick two deterministic non-scenario changes (around D8 and D20)
    for d, chg_app, inc_app in ((8, "APP-CRM", "APP-MKT"), (19, "APP-WEB", "APP-NTF")):
        c_dt = day_dt(d, hour=11)
        ctx.changes.append({
            "change_id": "",
            "planned_start": iso_z(c_dt),
            "actual_start": iso_z(c_dt),
            "reported_at": iso_z(c_dt + timedelta(minutes=30)),
            "app_id": chg_app,
            "change_type": "config",
            "title": "Routine timeout tuning on non-payment service",
            "description": "Adjusted idle socket keepalive setting.",
            "risk_rating": "Low",
            "outcome": "Successful",
            "approved_by_ou": "OU-CXS",
        })
        i_dt = day_dt(d, hour=17)
        ctx.incidents.append({
            "incident_id": "",
            "version": 1,
            "start_time": iso_z(i_dt),
            "end_time": iso_z(i_dt + timedelta(minutes=25)),
            "reported_at": iso_z(i_dt + timedelta(minutes=35)),
            "title": "Coincidental minor template cache miss",
            "description": "Unrelated transient Sev4 resolved automatically.",
            "severity": "Sev4",
            "status": "Resolved",
            "app_ids": inc_app,
            "vendor_ids": "",
            "customers_affected": 0,
            "root_cause_category": "Transient",
            "linked_change_id": "",
        })

    # NL-6 (D52): card_testing burst x4 one afternoon, blocked, no losses, control effective
    for _ in range(10):
        det = day_dt(52, hour=int(ctx.rng.integers(14, 18)), minute=int(ctx.rng.integers(0, 59)))
        ctx.security_alerts.append({
            "alert_id": "",
            "detected_at": iso_z(det),
            "reported_at": iso_z(det + timedelta(minutes=10)),
            "alert_type": "card_testing",
            "severity": "Med",
            "app_id": "APP-CRD",
            "src_asn": 64598,
            "src_ip_range": "203.0.113.77/32",
            "count_events": 140,
            "status": "Closed",
            "analyst_note": "BIN enumeration burst blocked by velocity rule; zero losses.",
        })
    ct6 = day_dt(52, hour=18)
    ctx.control_tests.append({
        "test_id": "",
        "control_id": "CTL-FRD-05",
        "test_date": iso_z(ct6),
        "reported_at": iso_z(ct6 + timedelta(hours=1)),
        "period_start": iso_z(day_dt(52, hour=12)),
        "period_end": iso_z(day_dt(52, hour=18)),
        "result": "Effective",
        "sample_size": 30,
        "exceptions": 0,
        "tester_notes": "All afternoon card testing alerts triaged and blocked promptly.",
    })

    # NL-7 (D47 06:00-16:00): SIEM security_alerts feed silent; backlog arrives at 18:00 delayed
    silence_start = day_dt(47, hour=6, minute=0)
    silence_end = day_dt(47, hour=16, minute=0)
    backlog_rep_base = day_dt(47, hour=18, minute=5)
    for idx, alert in enumerate(ctx.security_alerts):
        # Parse ISO Z quickly via string comparison (same UTC format)
        det_s = alert["detected_at"]
        if iso_z(silence_start) <= det_s <= iso_z(silence_end):
            alert["reported_at"] = iso_z(backlog_rep_base + timedelta(minutes=idx % 20))
        elif iso_z(silence_start) <= alert["reported_at"] <= iso_z(day_dt(47, hour=17, minute=59)):
            alert["reported_at"] = iso_z(backlog_rep_base + timedelta(minutes=idx % 20))
