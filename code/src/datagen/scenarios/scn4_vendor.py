"""SCN-4: Ambiguous emergence — Possible tokenisation-vendor degradation (PLAN.md §9.4)."""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from datagen.context import DataGenContext, day_dt, iso_z


def _override_kri(ctx: DataGenContext, kri_id: str, day_num: int, value: float, rag: str, commentary: str) -> None:
    target_prefix = day_dt(day_num, hour=0).strftime("%Y-%m-%d")
    for obs in ctx.kri_observations:
        if obs["kri_id"] == kri_id and obs["period_end"].startswith(target_prefix):
            obs["value"] = value
            obs["rag"] = rag
            obs["commentary"] = commentary
            return
    end_dt = day_dt(day_num, hour=23, minute=59)
    ctx.kri_observations.append({
        "obs_id": "",
        "kri_id": kri_id,
        "period_end": iso_z(end_dt),
        "reported_at": iso_z(end_dt + timedelta(hours=2)),
        "value": value,
        "rag": rag,
        "commentary": commentary,
    })


def apply(ctx: DataGenContext) -> int:
    """Apply SCN-4 delayed/missing/contradictory records; returns shift applied."""
    shift = int(ctx.rng.integers(-ctx.jitter_days, ctx.jitter_days + 1)) if ctx.jitter_days > 0 else 0
    off = int(ctx.scenario_offsets.get("SCN-4", 0))
    ctx.scenario_shifts["SCN-4"] = shift + off

    def d(day_num: int) -> int:
        return max(26 + off, min(min(48 + off, ctx.num_days), day_num + shift + off))

    # D28 (Mon): KRI-04 = 340 ms Amber
    _override_kri(ctx, "KRI-04", d(28), 340.0, "Amber", "Tokenisation vendor p95 latency ticked above 300ms amber mark.")

    # D32 event / D36 reported (delayed 4d!): INCIDENT Sev3 intermittent tokenisation timeouts
    inc32 = day_dt(d(32), hour=14)
    rep36 = day_dt(d(36), hour=9, minute=30)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc32),
        "end_time": iso_z(inc32 + timedelta(minutes=40)),
        "reported_at": iso_z(rep36),
        "title": "Intermittent tokenisation timeouts on card authorisation (40 min)",
        "description": "Delayed incident filing: APP-CRD saw upstream VND-TKV token call timeouts.",
        "severity": "Sev3",
        "status": "Resolved",
        "app_ids": "APP-CRD",
        "vendor_ids": "VND-TKV",
        "customers_affected": 620,
        "root_cause_category": "Under investigation",
        "linked_change_id": "",
    })

    # D33-D34: TELEMETRY APP-CRD token_call_error_pct & latency_p95_ms missing 40h (monitoring agent outage)
    s_hr = (d(33) - 1) * 24 + 6  # D33 06:00 -> D34 22:00 (40 hours)
    e_hr = s_hr + 40
    for mid in ("token_call_error_pct", "latency_p95_ms"):
        if ("APP-CRD", mid) in ctx.telemetry:
            ctx.telemetry[("APP-CRD", mid)]["values"][s_hr:e_hr] = np.nan

    # D35: BUSINESS_EVENT vendor_notice from VND-TKV: "All systems operational — no incidents this week"
    be35 = day_dt(d(35), hour=10)
    ctx.business_events.append({
        "event_id": "",
        "start_time": iso_z(day_dt(d(29), hour=0)),
        "end_time": iso_z(day_dt(d(35), hour=23, minute=59)),
        "reported_at": iso_z(be35),
        "event_type": "vendor_notice",
        "title": "VND-TKV weekly status notice: All systems operational",
        "description": "VaultCore Tokenization (VND-TKV) weekly bulletin states no incidents occurred this week.",
        "app_ids": "APP-CRD",
        "expected_volume_uplift_pct": "",
        "source": "VND-TKV",
    })

    # D35 (Mon): KRI-04 = 290 ms (back just below amber)
    _override_kri(ctx, "KRI-04", d(35), 290.0, "Green", "Vendor latency reported at 290ms, marginally below amber.")

    # D37: CONTROL_TEST CTL-TPV-01 Effective — sample period D22-D31 (doesn't cover D32-D36!)
    ct37 = day_dt(d(37), hour=15)
    ctx.control_tests.append({
        "test_id": "",
        "control_id": "CTL-TPV-01",
        "test_date": iso_z(ct37),
        "reported_at": iso_z(ct37 + timedelta(hours=2)),
        "period_start": iso_z(day_dt(d(22), hour=0)),
        "period_end": iso_z(day_dt(d(31), hour=23, minute=59)),
        "result": "Effective",
        "sample_size": 20,
        "exceptions": 0,
        "tester_notes": "Vendor SLA monitoring effective for sample period D22-D31.",
    })

    # D38: COMPLAINT 3 card payment declined at checkout
    comp_texts = [
        "Card payment declined at checkout during token validation.",
        "Online card purchase declined repeatedly with upstream error.",
        "Checkout card auth failed; retry worked 10 mins later.",
    ]
    for i in range(3):
        rec = day_dt(d(38), hour=11 + i * 2)
        ctx.complaints.append({
            "complaint_id": "",
            "received_at": iso_z(rec),
            "reported_at": iso_z(rec + timedelta(hours=1)),
            "channel": "app",
            "product": "Card",
            "category": "Card Services",
            "text": comp_texts[i],
            "app_id": "APP-CRD",
            "resolution_status": "Open",
            "resolution_code": "",
        })

    # D40: ISSUE Low Vendor SLA reports delivered 5 days late
    iss40 = day_dt(d(40), hour=11)
    ctx.issues.append({
        "issue_id": "",
        "version": 1,
        "opened_at": iso_z(iss40),
        "reported_at": iso_z(iss40 + timedelta(hours=4)),
        "title": "Vendor SLA reports from VND-TKV delivered 5 days late",
        "description": "Delayed third-party reporting obscures weekly tokenisation latency peaks.",
        "severity": "Low",
        "status": "Open",
        "owner_ou": "OU-TPM",
        "app_ids": "APP-CRD",
        "control_ids": "CTL-TPV-01",
        "due_date": iso_z(iss40 + timedelta(days=30)),
        "closed_at": "",
        "category": "Third Party",
    })

    # D42 (Mon): KRI-04 = 360 ms Amber again
    _override_kri(ctx, "KRI-04", d(42), 360.0, "Amber", "Tokenisation vendor p95 latency back to 360ms Amber.")
    return shift
