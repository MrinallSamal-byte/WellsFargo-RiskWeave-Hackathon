"""SCN-2: True emergence #2 — Payment-gateway capacity exhaustion after pool down-sizing (PLAN.md §9.4)."""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from datagen.context import DataGenContext, day_dt, iso_z


def _set_daily_telemetry(ctx: DataGenContext, app_id: str, metric_id: str, day_num: int, target_mean: float, std: float) -> None:
    key = (app_id, metric_id)
    if key not in ctx.telemetry:
        return
    vals = ctx.telemetry[key]["values"]
    s_hr = (day_num - 1) * 24
    e_hr = day_num * 24
    vals[s_hr:e_hr] = np.clip(target_mean + ctx.rng.normal(0.0, std, size=24), 0.0, 10000.0)


def apply(ctx: DataGenContext) -> int:
    """Apply SCN-2 records with optional jitter shift; returns shift applied."""
    shift = int(ctx.rng.integers(-ctx.jitter_days, ctx.jitter_days + 1)) if ctx.jitter_days > 0 else 0
    off = int(ctx.scenario_offsets.get("SCN-2", 0))
    ctx.scenario_shifts["SCN-2"] = shift + off

    def d(day_num: int) -> int:
        return max(51 + off, min(min(70 + off, ctx.num_days), day_num + shift + off))

    # D51: CHANGE config reduce DB connection pool max 200 -> 120
    c51 = day_dt(d(51), hour=4)
    ctx.changes.append({
        "change_id": "",
        "_ref_key": "SCN2_POOL_RESIZE",
        "planned_start": iso_z(c51),
        "actual_start": iso_z(c51),
        "reported_at": iso_z(c51 + timedelta(minutes=30)),
        "app_id": "APP-PGW",
        "change_type": "config",
        "title": "APP-PGW config reduce DB connection pool max 200 to 120",
        "description": "Cost optimisation change lowering database conn pool ceiling on payment gateway.",
        "risk_rating": "Medium",
        "outcome": "Successful",
        "approved_by_ou": "OU-PLE",
    })

    # D52-D61 telemetry climb (with recovery dip D56-D57)
    pool_curve = {
        52: 55.0,
        53: 63.0,
        54: 71.0,
        55: 78.0,
        56: 46.0,  # recovery
        57: 49.0,  # recovery
        58: 84.0,
        59: 88.0,
        60: 91.0,
        61: 93.0,
        62: 97.0,
        63: 92.0,
    }
    lat_curve = {
        52: 215.0,
        53: 240.0,
        54: 280.0,
        55: 330.0,
        56: 190.0,
        57: 205.0,
        58: 860.0,
        59: 940.0,
        60: 1080.0,
        61: 1240.0,
        62: 1850.0,
    }
    for dn, pool_v in pool_curve.items():
        _set_daily_telemetry(ctx, "APP-PGW", "db_pool_utilization_pct", d(dn), pool_v, 2.5)
    for dn, lat_v in lat_curve.items():
        _set_daily_telemetry(ctx, "APP-PGW", "latency_p95_ms", d(dn), lat_v, 25.0)
        if dn >= 58:
            _set_daily_telemetry(ctx, "APP-PGW", "error_rate_pct", d(dn), 0.55 + (dn - 58) * 0.15, 0.05)

    # D53: DEFECT P3 retry bursts on APP-P2P
    def53 = day_dt(d(53), hour=14)
    ctx.defects.append({
        "defect_id": "",
        "created_at": iso_z(def53),
        "reported_at": iso_z(def53 + timedelta(hours=2)),
        "app_id": "APP-P2P",
        "component": "gateway-client",
        "title": "Client retry on 504 lacks jitter causing retry bursts",
        "description": "Tight retry loop amplifies gateway timeout load under connection pool saturation.",
        "priority": "P3",
        "status": "Open",
        "fixed_in_change_id": "",
    })

    # D54: INCIDENT Sev4 8 min elevated 504s
    inc54 = day_dt(d(54), hour=15)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc54),
        "end_time": iso_z(inc54 + timedelta(minutes=8)),
        "reported_at": iso_z(inc54 + timedelta(minutes=25)),
        "title": "8 min elevated 504 timeouts on payment gateway",
        "description": "Brief 504 timeout spike on APP-PGW during midday peak; auto-recovered.",
        "severity": "Sev4",
        "status": "Resolved",
        "app_ids": "APP-PGW",
        "vendor_ids": "",
        "customers_affected": 180,
        "root_cause_category": "Under investigation",
        "linked_change_id": "",
    })

    # D55: CONTROL_TEST CTL-CAP-01 Ineffective
    ct55 = day_dt(d(55), hour=14)
    ctx.control_tests.append({
        "test_id": "",
        "control_id": "CTL-CAP-01",
        "test_date": iso_z(ct55),
        "reported_at": iso_z(ct55 + timedelta(hours=2)),
        "period_start": iso_z(day_dt(d(51), hour=0)),
        "period_end": iso_z(day_dt(d(55), hour=12)),
        "result": "Ineffective",
        "sample_size": 10,
        "exceptions": 4,
        "tester_notes": "Gateway autoscaling triggers on CPU only; DB conn pool saturation not detected.",
    })

    # D56: CHANGE on-call recycles gateway pods (recovery)
    c56 = day_dt(d(56), hour=8)
    ctx.changes.append({
        "change_id": "",
        "planned_start": iso_z(c56),
        "actual_start": iso_z(c56),
        "reported_at": iso_z(c56 + timedelta(minutes=30)),
        "app_id": "APP-PGW",
        "change_type": "infrastructure",
        "title": "Emergency pod recycle on payment gateway",
        "description": "Unplanned rolling restart of APP-PGW pods to clear stale DB connections.",
        "risk_rating": "Medium",
        "outcome": "Successful",
        "approved_by_ou": "OU-PLE",
    })

    # D58: INCIDENT Sev3 25 min payment timeouts, pool exhausted
    inc58 = day_dt(d(58), hour=13)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc58),
        "end_time": iso_z(inc58 + timedelta(minutes=25)),
        "reported_at": iso_z(inc58 + timedelta(minutes=20)),
        "title": "25 min payment timeouts; DB connection pool exhausted on gateway",
        "description": "Connection pool depletion caused 504 timeouts across card and P2P payments.",
        "severity": "Sev3",
        "status": "Resolved",
        "app_ids": "APP-PGW;APP-P2P",
        "vendor_ids": "",
        "customers_affected": 1450,
        "root_cause_category": "Under investigation",
        "linked_change_id": "",
    })

    # D58-D61 KRI-03 Amber
    for dn, val, rag in ((58, 860.0, "Amber"), (59, 940.0, "Amber"), (60, 1080.0, "Amber"), (61, 1240.0, "Amber"), (62, 1850.0, "Red")):
        target_prefix = day_dt(d(dn), hour=0).strftime("%Y-%m-%d")
        matched = False
        for obs in ctx.kri_observations:
            if obs["kri_id"] == "KRI-03" and obs["period_end"].startswith(target_prefix):
                obs["value"] = val
                obs["rag"] = rag
                obs["commentary"] = "Gateway p95 latency elevated due to connection pool saturation."
                matched = True
                break
        if not matched:
            end_dt = day_dt(d(dn), hour=23, minute=59)
            ctx.kri_observations.append({
                "obs_id": "",
                "kri_id": "KRI-03",
                "period_end": iso_z(end_dt),
                "reported_at": iso_z(end_dt + timedelta(hours=2)),
                "value": val,
                "rag": rag,
                "commentary": "Gateway p95 latency elevated due to connection pool saturation.",
            })

    # D59: ISSUE Medium Gateway capacity model not updated
    iss59 = day_dt(d(59), hour=11)
    ctx.issues.append({
        "issue_id": "",
        "version": 1,
        "opened_at": iso_z(iss59),
        "reported_at": iso_z(iss59 + timedelta(hours=3)),
        "title": "Gateway capacity model not updated after config changes",
        "description": "Autoscaling and DB pool sizing thresholds drift out of sync with traffic profile.",
        "severity": "Medium",
        "status": "Open",
        "owner_ou": "OU-PLE",
        "app_ids": "APP-PGW",
        "control_ids": "CTL-CAP-01",
        "due_date": iso_z(iss59 + timedelta(days=14)),
        "closed_at": "",
        "category": "Capacity",
    })

    # D60-D61: COMPLAINT "payment failed" / "stuck pending" 3x baseline
    comp_texts = [
        "Payment failed with gateway timeout error at checkout.",
        "Transfer stuck pending after 504 timeout on payment screen.",
        "Card pymt timed out twice; retry showed connection error.",
        "P2P payment failed due to timeout during peak hour.",
        "Payment stuck pending for 20 minutes after gateway error.",
    ]
    for dn in (60, 61):
        for i in range(9):
            rec = day_dt(d(dn), hour=10 + (i % 10), minute=(i * 9) % 60)
            ctx.complaints.append({
                "complaint_id": "",
                "received_at": iso_z(rec),
                "reported_at": iso_z(rec + timedelta(minutes=30)),
                "channel": "app",
                "product": "P2P" if i % 2 == 0 else "Card",
                "category": "Transfers" if i % 2 == 0 else "Card Services",
                "text": ctx.pick(comp_texts),
                "app_id": "APP-PGW",
                "resolution_status": "Open",
                "resolution_code": "",
            })

    # D61: DEFECT P2 pool saturation alert threshold set at 98% — too late
    def61 = day_dt(d(61), hour=10)
    ctx.defects.append({
        "defect_id": "",
        "created_at": iso_z(def61),
        "reported_at": iso_z(def61 + timedelta(hours=2)),
        "app_id": "APP-PGW",
        "component": "monitoring",
        "title": "Pool saturation alert threshold set at 98% fires too late",
        "description": "CTL-CAP-02 threshold misses prolonged 85-95% connection pool queueing and 504s.",
        "priority": "P2",
        "status": "Open",
        "fixed_in_change_id": "",
    })

    # D62: Materialisation Sev2 2h outage, 38k failed payments
    inc62 = day_dt(d(62), hour=12)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc62),
        "end_time": iso_z(inc62 + timedelta(hours=2)),
        "reported_at": iso_z(inc62 + timedelta(minutes=15)),
        "title": "Payment gateway Sev2 2h outage from DB pool exhaustion",
        "description": "Complete connection pool exhaustion caused 38,000 failed payment transactions.",
        "severity": "Sev2",
        "status": "Open",
        "app_ids": "APP-PGW;APP-P2P;APP-CRD",
        "vendor_ids": "",
        "customers_affected": 38000,
        "root_cause_category": "Capacity Saturation",
        "linked_change_id": "",
    })
    return shift
