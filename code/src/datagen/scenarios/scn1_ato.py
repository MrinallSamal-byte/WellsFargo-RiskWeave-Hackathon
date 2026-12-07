"""SCN-1: True emergence — Account takeover via degraded device binding + OTP fallback (PLAN.md §9.4)."""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from datagen.context import DataGenContext, day_dt, iso_z

_P2P_COMPLAINT_POOLS = {
    "early": [
        "Did not recognise a small P2P txn on my mobile app.",
        "Logged in and saw an unrecognised transfer I didn't make.",
        "Someone initiated a P2P payment from my acct without prompt.",
        "Saw an unknown mobile transfer pending in history.",
        "Mobile P2P transfer sent without my approval or OTP prompt.",
    ],
    "late": [
        "Unauthorised transfer on mobile P2P; new device logged in without step-up OTP.",
        "Password changed not by me and unauthorised P2P transfer drained balance.",
        "Account takeover: new device login from unknown phone followed by P2P txn.",
        "Unrecognised P2P transfer after SMS OTP failed to arrive; email used instead.",
        "Alerted to new device login and unauthorised transfer out of checking.",
    ],
}

_ATO_ALERTS = [
    "Credential stuffing wave from ASN 64601 hitting login endpoint; some sessions missing deviceId.",
    "Multiple failed then successful logins from ASN 64601 targeting mobile API.",
    "High-velocity cred stuffing probes against auth gateway; device binding skipped on empty payload.",
    "Automated login attempts from new proxy ASN 64601; step-up SMS delayed.",
    "New device login + impossible travel correlation on P2P sender sessions.",
]


def _set_daily_telemetry(ctx: DataGenContext, app_id: str, metric_id: str, day_num: int, target_mean: float, std: float) -> None:
    key = (app_id, metric_id)
    if key not in ctx.telemetry:
        return
    vals = ctx.telemetry[key]["values"]
    s_hr = (day_num - 1) * 24
    e_hr = day_num * 24
    vals[s_hr:e_hr] = np.clip(target_mean + ctx.rng.normal(0.0, std, size=24), 0.0, 100.0)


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
    """Apply SCN-1 records with optional jitter shift; returns shift applied in days."""
    shift = int(ctx.rng.integers(-ctx.jitter_days, ctx.jitter_days + 1)) if ctx.jitter_days > 0 else 0
    off = int(ctx.scenario_offsets.get("SCN-1", 0))
    ctx.scenario_shifts["SCN-1"] = shift + off

    def d(day_num: int) -> int:
        return max(22 + off, min(min(70 + off, ctx.num_days), day_num + shift + off))

    # D22: CHANGE APP-MOB release 7.4 (device intelligence SDK VND-DSL)
    c22 = day_dt(d(22), hour=7)
    ctx.changes.append({
        "change_id": "",
        "_ref_key": "SCN1_REL_74",
        "planned_start": iso_z(c22),
        "actual_start": iso_z(c22 + timedelta(minutes=10)),
        "reported_at": iso_z(c22 + timedelta(minutes=45)),
        "app_id": "APP-MOB",
        "change_type": "release",
        "title": "APP-MOB release 7.4 new device intelligence SDK integration",
        "description": "Upgraded VND-DSL device-fingerprint SDK across iOS and Android clients.",
        "risk_rating": "Medium",
        "outcome": "Successful",
        "approved_by_ou": "OU-DPO",
    })

    # D23: DEFECT APP-MOB P3 deviceId empty on Android 14
    def23 = day_dt(d(23), hour=11)
    ctx.defects.append({
        "defect_id": "",
        "created_at": iso_z(def23),
        "reported_at": iso_z(def23 + timedelta(hours=3)),
        "app_id": "APP-MOB",
        "component": "device-fp-sdk",
        "title": "deviceId empty on some Android 14 builds in SDK init race",
        "description": "Mobile auth payload occasionally omits device_fp token when SDK warm init lags.",
        "priority": "P3",
        "status": "Open",
        "fixed_in_change_id": "",
    })

    # D23-D29: TELEMETRY device_fp_null_rate_pct climbs 0.7 -> 1.6
    null_curve = {23: 0.70, 24: 0.85, 25: 1.00, 26: 1.15, 27: 1.30, 28: 1.45, 29: 1.60}
    for dn, mean in null_curve.items():
        _set_daily_telemetry(ctx, "APP-MOB", "device_fp_null_rate_pct", d(dn), mean, 0.08)

    # D25: SECURITY_ALERT credential_stuffing 4/day from private ASN 64601
    for dn in range(25, 30):
        count = 4 if dn in (25, 26) else 3
        for i in range(count):
            det = day_dt(d(dn), hour=8 + i * 3, minute=15)
            ctx.security_alerts.append({
                "alert_id": "",
                "detected_at": iso_z(det),
                "reported_at": iso_z(det + timedelta(minutes=25)),
                "alert_type": "credential_stuffing",
                "severity": "Med",
                "app_id": "APP-IAM",
                "src_asn": 64601,
                "src_ip_range": "198.51.100.201/32",
                "count_events": 45 + dn,
                "status": "Open",
                "analyst_note": ctx.pick(_ATO_ALERTS),
            })

    # D27: CONTROL_TEST CTL-FRD-03 Partially Effective
    ct27 = day_dt(d(27), hour=15)
    ctx.control_tests.append({
        "test_id": "",
        "control_id": "CTL-FRD-03",
        "test_date": iso_z(ct27),
        "reported_at": iso_z(ct27 + timedelta(hours=2)),
        "period_start": iso_z(day_dt(d(22), hour=0)),
        "period_end": iso_z(day_dt(d(26), hour=23, minute=59)),
        "result": "Partially Effective",
        "sample_size": 25,
        "exceptions": 2,
        "tester_notes": "2/25 sampled P2P transfers bypassed device-binding check; deviceId null in payload.",
    })

    # D28: COMPLAINT 4 complaints "didn't make this transfer"
    for i in range(4):
        rec = day_dt(d(28), hour=10 + i * 2)
        ctx.complaints.append({
            "complaint_id": "",
            "received_at": iso_z(rec),
            "reported_at": iso_z(rec + timedelta(hours=1)),
            "channel": "app",
            "product": "P2P",
            "category": ctx.maybe_wrong_category("Transfers", ["Transfers", "Statements", "Access"]),
            "text": ctx.pick(_P2P_COMPLAINT_POOLS["early"]),
            "app_id": "APP-MOB" if i % 2 == 0 else "APP-P2P",
            "resolution_status": "Open",
            "resolution_code": "",
        })

    # D29: ISSUE Medium FR-VEL-03 permissive fallback
    iss29 = day_dt(d(29), hour=13)
    ctx.issues.append({
        "issue_id": "",
        "version": 1,
        "opened_at": iso_z(iss29),
        "reported_at": iso_z(iss29 + timedelta(hours=6)),
        "title": "Velocity rule FR-VEL-03 evaluates as pass when device attributes missing",
        "description": "Empty device binding token bypasses step-up velocity score check on P2P transfers.",
        "severity": "Medium",
        "status": "Open",
        "owner_ou": "OU-FRO",
        "app_ids": "APP-FRD;APP-P2P",
        "control_ids": "CTL-FRD-03",
        "due_date": iso_z(iss29 + timedelta(days=21)),
        "closed_at": "",
        "category": "Control Deficiency",
    })

    # D30-D32: Temporary recovery — CHANGE hotfix 7.4.1; null rate dips to 0.55%
    c30 = day_dt(d(30), hour=6)
    ctx.changes.append({
        "change_id": "",
        "_ref_key": "SCN1_HOTFIX_741",
        "planned_start": iso_z(c30),
        "actual_start": iso_z(c30 + timedelta(minutes=15)),
        "reported_at": iso_z(c30 + timedelta(minutes=45)),
        "app_id": "APP-MOB",
        "change_type": "release",
        "title": "APP-MOB hotfix 7.4.1 SDK init fix for iOS and Android 14",
        "description": "Patched race condition in device fingerprint SDK initialisation on Android 14.",
        "risk_rating": "Medium",
        "outcome": "Successful",
        "approved_by_ou": "OU-DPO",
    })
    for dn, mean in ((30, 0.55), (31, 0.50), (32, 0.55)):
        _set_daily_telemetry(ctx, "APP-MOB", "device_fp_null_rate_pct", d(dn), mean, 0.06)

    # D33-D38: Recurrence & acceleration
    for dn, mean in ((33, 1.25), (34, 1.55), (35, 1.85), (36, 2.05), (37, 2.25), (38, 2.40)):
        _set_daily_telemetry(ctx, "APP-MOB", "device_fp_null_rate_pct", d(dn), mean, 0.09)

    for dn, cnt in ((33, 6), (34, 8), (35, 10), (36, 12), (37, 14), (38, 16)):
        for i in range(cnt):
            det = day_dt(d(dn), hour=i % 24, minute=(i * 11) % 60)
            atype = "credential_stuffing" if i % 3 != 2 else ("new_device_login" if i % 2 == 0 else "impossible_travel")
            sev = "High" if i % 2 == 0 else "Med"
            ctx.security_alerts.append({
                "alert_id": "",
                "detected_at": iso_z(det),
                "reported_at": iso_z(det + timedelta(minutes=20)),
                "alert_type": atype,
                "severity": sev,
                "app_id": "APP-IAM" if atype == "credential_stuffing" else "APP-MOB",
                "src_asn": 64601,
                "src_ip_range": f"198.51.100.{200 + (i % 20)}/32",
                "count_events": 80 + dn * 2,
                "status": "Open",
                "analyst_note": ctx.pick(_ATO_ALERTS),
            })

    # D34: INCIDENT Sev3 OTP SMS delivery delays via VND-SMS; email fallback
    inc34 = day_dt(d(34), hour=10)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc34),
        "end_time": iso_z(inc34 + timedelta(hours=6)),
        "reported_at": iso_z(inc34 + timedelta(minutes=30)),
        "title": "OTP SMS delivery delays via VND-SMS (6h); email fallback active",
        "description": "Step-up OTP verification on APP-IAM fell back to email verification during VND-SMS degradation.",
        "severity": "Sev3",
        "status": "Resolved",
        "app_ids": "APP-IAM;APP-NTF",
        "vendor_ids": "VND-SMS",
        "customers_affected": 4200,
        "root_cause_category": "Vendor Latency",
        "linked_change_id": "",
    })
    _set_daily_telemetry(ctx, "APP-IAM", "otp_delivery_success_pct", d(34), 91.0, 0.6)
    _set_daily_telemetry(ctx, "APP-IAM", "otp_delivery_success_pct", d(35), 95.8, 0.5)

    # D35: KRI-01 (week) = 5 -> Amber (note D35 is Mon 2026-10-05)
    _override_kri(ctx, "KRI-01", d(35), 5, "Amber", "Confirmed ATO count rose to 5 this week across mobile P2P.")
    _override_kri(ctx, "KRI-06", d(35), 4.8, "Amber", "Failed login rate exceeded 4% amber threshold on APP-IAM.")

    # D36: ORE External Fraud $2,400, 3 customers
    ore36 = day_dt(d(36), hour=14)
    ctx.ores.append({
        "ore_id": "",
        "event_date": iso_z(ore36),
        "reported_at": iso_z(ore36 + timedelta(hours=4)),
        "discovered_at": iso_z(ore36 + timedelta(hours=2)),
        "title": "Unauthorised mobile P2P transfers reimbursed (3 accts)",
        "description": "Three customers reported new-device P2P account takeover losses following email OTP fallback.",
        "event_type": "External Fraud",
        "gross_loss_amount": 2400.0,
        "recovery_amount": 0.0,
        "currency": "USD",
        "app_ids": "APP-MOB;APP-P2P;APP-FRD",
        "process_ids": "PRC-P2P;PRC-LOGIN",
        "status": "Under review",
    })

    # D36-D38: COMPLAINT accelerating 6, 7, 9/day
    for dn, cnt in ((36, 6), (37, 7), (38, 9)):
        for i in range(cnt):
            rec = day_dt(d(dn), hour=7 + (i * 2) % 16, minute=(i * 17) % 60)
            ctx.complaints.append({
                "complaint_id": "",
                "received_at": iso_z(rec),
                "reported_at": iso_z(rec + timedelta(minutes=45)),
                "channel": "app" if i % 2 == 0 else "phone",
                "product": "P2P",
                "category": ctx.maybe_wrong_category("Transfers", ["Transfers", "Authentication", "Disputes"]),
                "text": ctx.pick(_P2P_COMPLAINT_POOLS["late"]),
                "app_id": "APP-P2P" if i % 2 == 0 else "APP-MOB",
                "resolution_status": "Open",
                "resolution_code": "FRAUD_CONFIRMED" if i == 0 else "",
            })

    # D37: KRI-02 backlog 64 -> Amber
    _override_kri(ctx, "KRI-02", d(37), 64.0, "Amber", "Fraud alert triage backlog exceeded 4h SLA.")
    _override_kri(ctx, "KRI-02", d(38), 88.0, "Amber", "Fraud alert triage queue continues growing.")

    # D38: ORE $5,100, 7 customers
    ore38 = day_dt(d(38), hour=15)
    ctx.ores.append({
        "ore_id": "",
        "event_date": iso_z(ore38),
        "reported_at": iso_z(ore38 + timedelta(hours=3)),
        "discovered_at": iso_z(ore38 + timedelta(hours=1)),
        "title": "Escalating P2P account takeover fraud losses (7 accts)",
        "description": "Seven mobile accounts drained via credential stuffing and unverified device binding.",
        "event_type": "External Fraud",
        "gross_loss_amount": 5100.0,
        "recovery_amount": 0.0,
        "currency": "USD",
        "app_ids": "APP-MOB;APP-P2P;APP-FRD",
        "process_ids": "PRC-P2P",
        "status": "Under review",
    })

    # D39: ISSUE High Fraud alert triage SLA breached
    iss39 = day_dt(d(39), hour=10)
    ctx.issues.append({
        "issue_id": "",
        "version": 1,
        "opened_at": iso_z(iss39),
        "reported_at": iso_z(iss39 + timedelta(hours=2)),
        "title": "Fraud alert triage SLA breached for 3 consecutive days",
        "description": "CTL-FRD-05 4h triage capacity overwhelmed by mobile credential stuffing alerts.",
        "severity": "High",
        "status": "Open",
        "owner_ou": "OU-FRO",
        "app_ids": "APP-FRD",
        "control_ids": "CTL-FRD-05",
        "due_date": iso_z(iss39 + timedelta(days=7)),
        "closed_at": "",
        "category": "Control Deficiency",
    })

    # D41: Materialisation — $186,000 ORE + Sev1 incident + D42 KRI-01=31 Red
    ore41 = day_dt(d(41), hour=11)
    ctx.ores.append({
        "ore_id": "",
        "event_date": iso_z(ore41),
        "reported_at": iso_z(ore41 + timedelta(hours=2)),
        "discovered_at": iso_z(ore41 + timedelta(hours=1)),
        "title": "Weekend P2P account takeover wave (140 accounts)",
        "description": "Large-scale unauthorised mobile P2P transfers exploiting empty device binding and email OTP fallback.",
        "event_type": "External Fraud",
        "gross_loss_amount": 186000.0,
        "recovery_amount": 12000.0,
        "currency": "USD",
        "app_ids": "APP-MOB;APP-P2P;APP-FRD;APP-IAM",
        "process_ids": "PRC-P2P;PRC-LOGIN",
        "status": "Open",
    })
    inc41 = day_dt(d(41), hour=9)
    ctx.incidents.append({
        "incident_id": "",
        "version": 1,
        "start_time": iso_z(inc41),
        "end_time": iso_z(inc41 + timedelta(hours=8)),
        "reported_at": iso_z(inc41 + timedelta(minutes=20)),
        "title": "Major mobile ATO wave affecting P2P transfers",
        "description": "Emergency response triggered after weekend spike in unauthorised P2P drains.",
        "severity": "Sev1",
        "status": "Open",
        "app_ids": "APP-MOB;APP-P2P;APP-FRD;APP-IAM",
        "vendor_ids": "VND-DSL;VND-SMS",
        "customers_affected": 140,
        "root_cause_category": "Control Bypass",
        "linked_change_id": "",
    })
    _override_kri(ctx, "KRI-01", d(42), 31, "Red", "Weekly confirmed ATO jumped to 31 (Red).")
    return shift
