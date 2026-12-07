"""SCN-5: Novel pattern — Duplicate debits from broken idempotency (taxonomy gap, PLAN.md §9.4)."""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from datagen.context import DataGenContext, day_dt, iso_z

_DUP_COMPLAINTS = [
    "Charged twice for one P2P transfer after mobile screen retried.",
    "Double charge posted to my ledger for a single transfer.",
    "Two identical debits deducted for one P2P payment.",
    "Duplicate debit appeared after retry on poor signal.",
    "Account debited twice for the exact same transfer reference.",
]


def apply(ctx: DataGenContext) -> int:
    """Apply SCN-5 unmapped duplicate-debit records; returns shift applied."""
    shift = int(ctx.rng.integers(-ctx.jitter_days, ctx.jitter_days + 1)) if ctx.jitter_days > 0 else 0
    off = int(ctx.scenario_offsets.get("SCN-5", 0))
    ctx.scenario_shifts["SCN-5"] = shift + off

    def d(day_num: int) -> int:
        return max(53 + off, min(min(70 + off, ctx.num_days), day_num + shift + off))

    # D54: CHANGE APP-P2P release 3.2 "new request-id generation for mobile retries"
    c54 = day_dt(d(54), hour=6)
    ctx.changes.append({
        "change_id": "",
        "planned_start": iso_z(c54),
        "actual_start": iso_z(c54),
        "reported_at": iso_z(c54 + timedelta(minutes=40)),
        "app_id": "APP-P2P",
        "change_type": "release",
        "title": "APP-P2P release 3.2 new request-id generation for mobile retries",
        "description": "Updated mobile retry client request-id middleware on P2P transfer service.",
        "risk_rating": "Low",
        "outcome": "Successful",
        "approved_by_ou": "OU-DPO",
    })

    # D56, D60, D66 KRI-05 rising (CTL-REC-01 -> RT-DATA)
    for dn, val, rag, note in (
        (56, 3, "Green", "Ledger reconciliation breaks ticked up slightly to 3."),
        (60, 7, "Amber", "Ledger reconciliation breaks rose to 7 (Amber) due to duplicate postings."),
        (66, 15, "Amber", "Ledger reconciliation breaks climbed to 15 from repeated double postings."),
    ):
        target_prefix = day_dt(d(dn), hour=0).strftime("%Y-%m-%d")
        matched = False
        for obs in ctx.kri_observations:
            if obs["kri_id"] == "KRI-05" and obs["period_end"].startswith(target_prefix):
                obs["value"] = val
                obs["rag"] = rag
                obs["commentary"] = note
                matched = True
                break
        if not matched:
            end_dt = day_dt(d(dn), hour=23, minute=59)
            ctx.kri_observations.append({
                "obs_id": "",
                "kri_id": "KRI-05",
                "period_end": iso_z(end_dt),
                "reported_at": iso_z(end_dt + timedelta(hours=2)),
                "value": val,
                "rag": rag,
                "commentary": note,
            })

    # D57 & D63: COMPLAINT double charge / charged twice
    for i in range(2):
        rec = day_dt(d(57), hour=10 + i * 4)
        ctx.complaints.append({
            "complaint_id": "",
            "received_at": iso_z(rec),
            "reported_at": iso_z(rec + timedelta(minutes=30)),
            "channel": "app",
            "product": "P2P",
            "category": "Transfers",
            "text": ctx.pick(_DUP_COMPLAINTS),
            "app_id": "APP-P2P",
            "resolution_status": "Open",
            "resolution_code": "",
        })
    for i in range(8):
        rec = day_dt(d(63), hour=8 + i)
        ctx.complaints.append({
            "complaint_id": "",
            "received_at": iso_z(rec),
            "reported_at": iso_z(rec + timedelta(minutes=30)),
            "channel": "app" if i % 2 == 0 else "phone",
            "product": "P2P",
            "category": "Disputes",
            "text": ctx.pick(_DUP_COMPLAINTS),
            "app_id": "APP-LDG" if i % 3 == 0 else "APP-P2P",
            "resolution_status": "Open",
            "resolution_code": "",
        })

    # D58: DEFECT P3 client retry regenerates idempotency key in v3.2
    def58 = day_dt(d(58), hour=13)
    ctx.defects.append({
        "defect_id": "",
        "created_at": iso_z(def58),
        "reported_at": iso_z(def58 + timedelta(hours=3)),
        "app_id": "APP-P2P",
        "component": "idempotency-middleware",
        "title": "Client retry regenerates idempotency key in v3.2",
        "description": "Mobile retry path generates a fresh idempotency key causing duplicate posting on ledger.",
        "priority": "P3",
        "status": "Open",
        "fixed_in_change_id": "",
    })

    # D59-D68: TELEMETRY APP-LDG duplicate_postings & refund_count up
    for idx, dn in enumerate(range(59, 69)):
        s_hr = (d(dn) - 1) * 24
        e_hr = d(dn) * 24
        dup_rate = 1.5 + idx * 0.9
        if ("APP-LDG", "duplicate_postings") in ctx.telemetry:
            ctx.telemetry[("APP-LDG", "duplicate_postings")]["values"][s_hr:e_hr] = np.clip(
                ctx.rng.poisson(dup_rate, size=24).astype(float), 0.0, 50.0
            )
        if ("APP-LDG", "refund_count") in ctx.telemetry:
            ctx.telemetry[("APP-LDG", "refund_count")]["values"][s_hr:e_hr] = np.clip(
                ctx.rng.poisson(8.0 + idx * 1.5, size=24).astype(float), 0.0, 100.0
            )

    # D61: ORE Execution/Process $1,900 duplicate debits refunded
    ore61 = day_dt(d(61), hour=15)
    ctx.ores.append({
        "ore_id": "",
        "event_date": iso_z(ore61),
        "reported_at": iso_z(ore61 + timedelta(hours=4)),
        "discovered_at": iso_z(ore61 + timedelta(hours=2)),
        "title": "Duplicate P2P debits refunded across settlement batch",
        "description": "Execution error caused double-posted P2P debits requiring customer refunds.",
        "event_type": "Execution, Delivery & Process Mgmt",
        "gross_loss_amount": 1900.0,
        "recovery_amount": 0.0,
        "currency": "USD",
        "app_ids": "APP-P2P;APP-LDG",
        "process_ids": "PRC-SETTLE;PRC-P2P",
        "status": "Under review",
    })

    # D64: ISSUE Medium Ledger dedupe check only within same batch window
    iss64 = day_dt(d(64), hour=12)
    ctx.issues.append({
        "issue_id": "",
        "version": 1,
        "opened_at": iso_z(iss64),
        "reported_at": iso_z(iss64 + timedelta(hours=3)),
        "title": "Ledger dedupe check only compares keys within same batch window",
        "description": "Cross-batch duplicate postings bypass reconciliation idempotency filter on APP-LDG.",
        "severity": "Medium",
        "status": "Open",
        "owner_ou": "OU-FIN",
        "app_ids": "APP-LDG",
        "control_ids": "CTL-REC-01",
        "due_date": iso_z(iss64 + timedelta(days=14)),
        "closed_at": "",
        "category": "Data Integrity",
    })
    return shift
