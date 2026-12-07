"""Baseline D1–D70 telemetry and background signal generator (PLAN.md §9.3)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import numpy as np

from datagen.context import DAY1, NUM_DAYS, DataGenContext, day_dt, iso_z

_BASELINE_INCIDENT_TEXTS = [
    ("Intermittent cache miss spike on edge worker", "Brief cache invalidation lag cleared after automated warm-up."),
    ("Scheduled certificate rotation alert", "TLS cert reload caused brief connection resets for a handful of sessions."),
    ("Minor UI render timeout on statement page", "Frontend asset CDN edge node returned transient 502s; self-healed."),
    ("Database read-replica replication lag 4s", "Short query queue during batch export; replica caught up automatically."),
    ("Push notification queue jitter", "Mobile push gateway experienced brief backoff; messages delivered within 8 min."),
]

_BASELINE_DEFECT_TEXTS = [
    ("Alignment overlap on dark mode tooltip", "Minor CSS padding issue on tablet viewport."),
    ("Verbose debug logging in health probe", "Health check prints redundant headers into stdout logs."),
    ("Date picker resets filter on tab switch", "State preservation bug in admin internal filter widget."),
    ("Retry interval hardcoded to 200ms in helper", "Config lookup skipped for non-critical background sync."),
    ("Pagination cursor skips duplicate timestamp tie", "Sorting tie-breaker missing in archive viewer endpoint."),
]

_BASELINE_ISSUE_TITLES = [
    ("Quarterly access review sign-off delayed", "Pending manager attestation for legacy contractor accounts."),
    ("Runbook contact list requires update", "On-call rotation alias points to retired distribution list."),
    ("Log retention bucket lifecycle policy gap", "Archive transition rule set to 120d instead of 90d."),
    ("Disaster recovery tabletop action open", "Documentation update for failover checklist awaiting signoff."),
    ("Batch job alert threshold calibration item", "Monitoring threshold produces occasional low-priority pages."),
    ("TLS cipher suite cleanup on internal proxy", "Legacy cipher still listed in non-internet-facing ingress config."),
    ("Test environment masking refresh overdue", "Lower-env dataset refresh lagged by 3 days."),
    ("Vendor quarterly attestation pending", "Routine compliance questionnaire awaiting vendor signature."),
    ("API rate limit header missing on v1 route", "Legacy endpoint omits X-RateLimit-Remaining metadata."),
    ("Service dependency CMDB tag incomplete", "Tier classification attribute missing on auxiliary microservice."),
]

_BASELINE_ALERT_NOTES = {
    "credential_stuffing": [
        "Automated login attempts from rotating proxy pool; throttled at edge.",
        "Repeated invalid password probes targeting legacy login route.",
        "Cred stuffing burst blocked by rate limiter; zero successful logins.",
    ],
    "new_device_login": [
        "Customer authenticated from newly observed handset OS build.",
        "First-time browser fingerprint seen; normal geolocation match.",
        "New device session registered after standard verification.",
    ],
    "bot_traffic": [
        "Headless scraper probing public product catalogue endpoints.",
        "Automated bot traffic mitigated by WAF challenge rule.",
        "Known crawler signature rate-limited at ingress gateway.",
    ],
    "impossible_travel": [
        "VPN exit node switch flagged as rapid location change; benign travel.",
        "Mobile carrier IP roam triggered geo-velocity rule.",
        "Corporate proxy routing anomaly flagged for review.",
    ],
    "card_testing": [
        "Low-value pre-auth probes declined by AVS/CVV check.",
        "Automated merchant check declined prior to settlement.",
        "Small-dollar auth retries blocked at gateway.",
    ],
    "policy_violation": [
        "Service account used deprecated header format on internal call.",
        "Non-standard user-agent detected on partner test sandbox.",
    ],
}

_BASELINE_COMPLAINT_TEXTS: dict[str, list[tuple[str, str]]] = {
    "P2P": [
        ("Transfers", "Transfer receipt email arrived 20 mins late after transfer completed."),
        ("Transfers", "Beneficiary nickname edit failed to save on first tap."),
        ("Fees", "Asked about daily P2P limit reset schedule in UTC."),
    ],
    "Card": [
        ("Card Services", "Contactless tap declined at transit gate, worked on chip insert."),
        ("Disputes", "Duplicate pending hold from hotel check-in cleared next day."),
        ("Statements", "Merchant name displayed as processor code on monthly PDF."),
    ],
    "Login": [
        ("Authentication", "Biometric prompt timed out after phone OS update; password worked."),
        ("Access", "Forgot username recovery took two attempts to send link."),
        ("Authentication", "Session expired sooner than usual while reading disclosures."),
    ],
    "Statements": [
        ("Statements", "Monthly e-statement PDF download stalled on slow connection."),
        ("Statements", "CSV export date column formatted in UTC instead of local time."),
    ],
    "Promotions": [
        ("Rewards", "Asked when referral bonus terms apply to new savings tier."),
        ("Rewards", "Promo banner dismissed button unresponsive on small screen."),
    ],
    "Other": [
        ("General", "Branch locator hours showed holiday schedule prematurely."),
        ("General", "Support chat reconnect dropped draft message."),
    ],
}

_BASELINE_CHANGE_TITLES = [
    ("Routine dependency security patch", "Updated minor library versions with regression suite green."),
    ("UI copy & accessibility label tweak", "Updated ARIA attributes and help tooltip copy."),
    ("Database index maintenance window", "Online index rebuild completed with zero lock contention."),
    ("Feature flag cleanup after rollout", "Removed deprecated experiment flag from service config."),
    ("Monitoring dashboard panel addition", "Added p50 latency panel to SRE observability view."),
]


def generate_baseline(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]]) -> None:
    """Populate D1–D70 normal baseline across telemetry and all discrete signal sources."""
    _generate_telemetry_baseline(ctx, refs)
    _generate_preexisting_issues(ctx, refs)
    _generate_daily_discrete_baseline(ctx, refs)
    _generate_baseline_kris_and_controls(ctx, refs)


def _generate_telemetry_baseline(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]]) -> None:
    total_hours = ctx.num_days * 24
    hours = np.arange(total_hours, dtype=float)
    hour_of_day = hours % 24.0
    day_of_week = ((hours // 24.0).astype(int) + 1) % 7  # 2026-09-01 is Tuesday (weekday=1 -> Sat=5, Sun=6)
    is_weekend = (day_of_week >= 5).astype(float)

    diurnal = 1.0 + 0.25 * np.sin((hour_of_day - 9.0) * np.pi / 12.0)
    weekend_factor = 1.0 - 0.25 * is_weekend

    for mdef in refs["metric_definitions"]:
        mid = mdef["metric_id"]
        aid = mdef["app_id"]
        mean = float(mdef["baseline_mean"])
        std = float(mdef["baseline_std"])
        min_v = float(mdef["min_val"])
        max_v = float(mdef["max_val"])

        if mid in {"request_count", "login_attempts"}:
            series = mean * diurnal * weekend_factor + ctx.rng.normal(0.0, std, size=total_hours)
        elif mid == "duplicate_postings":
            series = ctx.rng.poisson(0.15, size=total_hours).astype(float)
        elif mid == "refund_count":
            series = ctx.rng.poisson(4.0 * weekend_factor, size=total_hours).astype(float)
        else:
            # Slight diurnal effect for latency/cpu/utilization
            scale = 1.0 + (0.08 * (diurnal - 1.0) if mid in {"latency_p95_ms", "cpu_pct", "db_pool_utilization_pct"} else 0.0)
            series = mean * scale + ctx.rng.normal(0.0, std, size=total_hours)

        series = np.clip(series, min_v, max_v)

        # 1% random missing points
        missing_mask = ctx.rng.random(total_hours) < 0.01
        series[missing_mask] = np.nan

        # 2 isolated single-hour random non-critical spikes (outside D17 which is reserved for NL-2)
        for _ in range(2):
            spike_hr = int(ctx.rng.integers(24, total_hours - 24))
            if mid in {"latency_p95_ms", "cpu_pct"}:
                series[spike_hr] = min(max_v, mean + 3.8 * std)

        ctx.telemetry[(aid, mid)] = {"unit": mdef["unit"], "values": series}


def _generate_preexisting_issues(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]]) -> None:
    app_ids = [a["app_id"] for a in refs["applications"]]
    ous = [o["org_unit_id"] for o in refs["org_units"]]
    for idx, (title, desc) in enumerate(_BASELINE_ISSUE_TITLES):
        opened_day = max(1, (idx % 12) + 1)
        opened = day_dt(opened_day, hour=10 + (idx % 5))
        rep = ctx.reported_after(opened, min_hours=1.0, max_hours=18.0)
        app_id = app_ids[idx % len(app_ids)]
        status = "Closed" if idx < 3 else ("In Remediation" if idx % 3 == 0 else "Open")
        closed_at = iso_z(day_dt(opened_day + 8, hour=16)) if status == "Closed" else ""
        sev = "Low" if idx % 2 == 0 else "Medium"
        ctx.issues.append({
            "issue_id": "",
            "_group_key": f"BASE_ISS_{idx}",
            "version": 1,
            "opened_at": iso_z(opened),
            "reported_at": iso_z(rep),
            "title": title,
            "description": desc,
            "severity": sev,
            "status": status,
            "owner_ou": ous[idx % len(ous)],
            "app_ids": app_id,
            "control_ids": "",
            "due_date": iso_z(opened + timedelta(days=30)),
            "closed_at": closed_at,
            "category": ctx.maybe_wrong_category("Governance", ["Governance", "Infrastructure", "Security", "Operations"]),
        })
        if idx in (4, 5):
            rep_v2 = day_dt(opened_day + 5, hour=14)
            ctx.issues.append({
                "issue_id": "",
                "_group_key": f"BASE_ISS_{idx}",
                "version": 2,
                "opened_at": iso_z(opened),
                "reported_at": iso_z(rep_v2),
                "title": title,
                "description": desc + " Remediation owner confirmed milestone.",
                "severity": sev,
                "status": "In Remediation",
                "owner_ou": ous[idx % len(ous)],
                "app_ids": app_id,
                "control_ids": "",
                "due_date": iso_z(opened + timedelta(days=30)),
                "closed_at": "",
                "category": "Governance",
            })


def _generate_daily_discrete_baseline(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]]) -> None:
    app_ids = [a["app_id"] for a in refs["applications"]]
    ous = [o["org_unit_id"] for o in refs["org_units"]]
    noise_s = ctx.noise_scale

    alert_rates = {
        "credential_stuffing": 2.0,
        "new_device_login": 6.0,
        "bot_traffic": 3.0,
        "impossible_travel": 1.0,
        "card_testing": 0.5,
        "policy_violation": 0.6,
    }
    alert_apps = {
        "credential_stuffing": ["APP-IAM", "APP-WEB"],
        "new_device_login": ["APP-MOB", "APP-WEB", "APP-IAM"],
        "bot_traffic": ["APP-WEB", "APP-MKT"],
        "impossible_travel": ["APP-IAM", "APP-MOB"],
        "card_testing": ["APP-CRD", "APP-PGW"],
        "policy_violation": ["APP-CRM", "APP-NTF"],
    }

    products = ["P2P", "Card", "Login", "Statements", "Promotions", "Other"]
    prod_weights = [0.22, 0.25, 0.20, 0.13, 0.10, 0.10]
    channels = ["app", "phone", "email", "branch"]
    all_cats = ["Transfers", "Card Services", "Disputes", "Authentication", "Access", "Statements", "Rewards", "General"]

    for d in range(1, ctx.num_days + 1):
        # Incidents: Poisson(0.4/day), Sev4 short resolved
        n_inc = int(ctx.rng.poisson(0.4 * noise_s))
        for _ in range(n_inc):
            h = int(ctx.rng.integers(1, 22))
            start = day_dt(d, hour=h, minute=int(ctx.rng.integers(0, 59)))
            end = start + timedelta(minutes=int(ctx.rng.integers(10, 45)))
            rep = ctx.reported_after(start, min_hours=0.25, max_hours=2.0)
            title, desc = _BASELINE_INCIDENT_TEXTS[int(ctx.rng.integers(0, len(_BASELINE_INCIDENT_TEXTS)))]
            aid = ctx.pick(app_ids)
            ctx.incidents.append({
                "incident_id": "",
                "version": 1,
                "start_time": iso_z(start),
                "end_time": iso_z(end),
                "reported_at": iso_z(rep),
                "title": title,
                "description": desc,
                "severity": "Sev4",
                "status": "Resolved",
                "app_ids": aid,
                "vendor_ids": "",
                "customers_affected": int(ctx.rng.integers(0, 15)),
                "root_cause_category": "Transient",
                "linked_change_id": "",
            })

        # Defects: Poisson(1.1/day)
        n_def = int(ctx.rng.poisson(1.1 * noise_s))
        for _ in range(n_def):
            created = day_dt(d, hour=int(ctx.rng.integers(8, 19)), minute=int(ctx.rng.integers(0, 59)))
            rep = ctx.reported_after(created, min_hours=0.5, max_hours=4.0)
            title, desc = _BASELINE_DEFECT_TEXTS[int(ctx.rng.integers(0, len(_BASELINE_DEFECT_TEXTS)))]
            prio = "P4" if float(ctx.rng.random()) < 0.7 else "P3"
            ctx.defects.append({
                "defect_id": "",
                "created_at": iso_z(created),
                "reported_at": iso_z(rep),
                "app_id": ctx.pick(app_ids),
                "component": ctx.pick(["ui", "api", "worker", "reporting"]),
                "title": title,
                "description": desc,
                "priority": prio,
                "status": "Closed" if d < ctx.num_days - 8 else "Open",
                "fixed_in_change_id": "",
            })

        # Changes: Poisson(1.3/day)
        n_chg = int(ctx.rng.poisson(1.3 * noise_s))
        for _ in range(n_chg):
            planned = day_dt(d, hour=int(ctx.rng.integers(1, 20)))
            actual = planned + timedelta(minutes=int(ctx.rng.integers(0, 20)))
            rep = ctx.reported_after(actual, min_hours=0.25, max_hours=3.0)
            title, desc = _BASELINE_CHANGE_TITLES[int(ctx.rng.integers(0, len(_BASELINE_CHANGE_TITLES)))]
            rolled_back = float(ctx.rng.random()) < (1.0 / 15.0)
            ctx.changes.append({
                "change_id": "",
                "planned_start": iso_z(planned),
                "actual_start": iso_z(actual),
                "reported_at": iso_z(rep),
                "app_id": ctx.pick(app_ids),
                "change_type": ctx.pick(["release", "config", "infrastructure"]),
                "title": title,
                "description": desc,
                "risk_rating": "Low",
                "outcome": "Rolled back" if rolled_back else "Successful",
                "approved_by_ou": ctx.pick(ous),
            })

        # Security alerts per type
        for atype, lam in alert_rates.items():
            cnt = int(ctx.rng.poisson(lam * noise_s))
            for _ in range(cnt):
                det = day_dt(d, hour=int(ctx.rng.integers(0, 24)), minute=int(ctx.rng.integers(0, 59)))
                rep = ctx.reported_after(det, min_hours=0.1, max_hours=1.5)
                is_fp = float(ctx.rng.random()) < 0.10
                sev = "Low" if float(ctx.rng.random()) < 0.78 else "Med"
                ctx.security_alerts.append({
                    "alert_id": "",
                    "detected_at": iso_z(det),
                    "reported_at": iso_z(rep),
                    "alert_type": atype,
                    "severity": sev,
                    "app_id": ctx.pick(alert_apps[atype]),
                    "src_asn": int(ctx.rng.integers(64512, 64590)),
                    "src_ip_range": f"198.51.100.{int(ctx.rng.integers(1, 250))}/32",
                    "count_events": int(ctx.rng.integers(2, 18)),
                    "status": "False Positive" if is_fp else "Closed",
                    "analyst_note": ctx.pick(_BASELINE_ALERT_NOTES[atype]),
                })

        # Customer complaints: Poisson(15/day)
        n_comp = int(ctx.rng.poisson(15.0 * noise_s))
        for _ in range(n_comp):
            rec = day_dt(d, hour=int(ctx.rng.integers(6, 23)), minute=int(ctx.rng.integers(0, 59)))
            rep = ctx.reported_after(rec, min_hours=0.2, max_hours=3.0)
            prod = products[int(ctx.rng.choice(len(products), p=prod_weights))]
            true_cat, text = _BASELINE_COMPLAINT_TEXTS[prod][int(ctx.rng.integers(0, len(_BASELINE_COMPLAINT_TEXTS[prod])))]
            cat = ctx.maybe_wrong_category(true_cat, all_cats)
            aid = {"P2P": "APP-P2P", "Card": "APP-CRD", "Login": "APP-IAM", "Statements": "APP-LDG", "Promotions": "APP-MKT", "Other": "APP-CRM"}[prod]
            if float(ctx.rng.random()) < 0.35:
                aid = ""  # exercise EntityInferenceLinker
            res_code = "NO_FAULT_FOUND" if float(ctx.rng.random()) < 0.6 else "CUSTOMER_ERROR"
            ctx.complaints.append({
                "complaint_id": "",
                "received_at": iso_z(rec),
                "reported_at": iso_z(rep),
                "channel": ctx.pick(channels),
                "product": prod,
                "category": cat,
                "text": text,
                "app_id": aid,
                "resolution_status": "Resolved",
                "resolution_code": res_code,
            })

        # Baseline OREs: ~8 minor operational errors over 70 days (non-scenario)
        if d % 9 == 4 and d <= 60:
            ev_dt = day_dt(d, hour=14)
            rep = ev_dt + timedelta(hours=24)
            loss = float(ctx.rng.integers(150, 750))
            ctx.ores.append({
                "ore_id": "",
                "event_date": iso_z(ev_dt),
                "reported_at": iso_z(rep),
                "discovered_at": iso_z(ev_dt + timedelta(hours=6)),
                "title": "Minor fee rebate adjustment",
                "description": "Manual fee waiver processed for routine branch inquiry.",
                "event_type": "Execution, Delivery & Process Mgmt",
                "gross_loss_amount": loss,
                "recovery_amount": loss,
                "currency": "USD",
                "app_ids": "APP-CRM",
                "process_ids": "PRC-DISPUTE",
                "status": "Closed",
            })


def _generate_baseline_kris_and_controls(ctx: DataGenContext, refs: dict[str, list[dict[str, Any]]]) -> None:
    # Weekly KRIs on Mondays (D7, D14, D21, D28, D35, D42, D49, D56, D63, D70)
    # Daily KRIs every day (green jitter unless overridden by scenario)
    for d in range(1, ctx.num_days + 1):
        end_dt = day_dt(d, hour=23, minute=59)
        rep_dt = end_dt + timedelta(hours=2)

        # KRI-02: daily, baseline ~22 (amber=50, red=120)
        ctx.kri_observations.append({
            "obs_id": "",
            "kri_id": "KRI-02",
            "period_end": iso_z(end_dt),
            "reported_at": iso_z(rep_dt),
            "value": round(float(np.clip(22.0 + ctx.rng.normal(0, 4.0), 5.0, 40.0)), 1),
            "rag": "Green",
            "commentary": "Fraud triage queue within 4h SLA.",
        })
        # KRI-03: daily, baseline ~220ms (amber=800, red=1500)
        ctx.kri_observations.append({
            "obs_id": "",
            "kri_id": "KRI-03",
            "period_end": iso_z(end_dt),
            "reported_at": iso_z(rep_dt),
            "value": round(float(np.clip(210.0 + ctx.rng.normal(0, 22.0), 140.0, 320.0)), 1),
            "rag": "Green",
            "commentary": "Gateway p95 latency nominal.",
        })
        # KRI-05: daily, baseline ~0-1 (amber=5, red=20)
        ctx.kri_observations.append({
            "obs_id": "",
            "kri_id": "KRI-05",
            "period_end": iso_z(end_dt),
            "reported_at": iso_z(rep_dt),
            "value": int(ctx.rng.choice([0, 1], p=[0.65, 0.35])),
            "rag": "Green",
            "commentary": "Daily ledger reconciliation balanced.",
        })
        # KRI-06: daily, baseline ~1.6% (amber=4, red=8)
        ctx.kri_observations.append({
            "obs_id": "",
            "kri_id": "KRI-06",
            "period_end": iso_z(end_dt),
            "reported_at": iso_z(rep_dt),
            "value": round(float(np.clip(1.6 + ctx.rng.normal(0, 0.3), 0.5, 3.0)), 2),
            "rag": "Green",
            "commentary": "Failed login percentage normal.",
        })

        # Weekly KRIs (D7, D14, ..., D70)
        if d % 7 == 0:
            # KRI-01 (amber=4, red=10)
            ctx.kri_observations.append({
                "obs_id": "",
                "kri_id": "KRI-01",
                "period_end": iso_z(end_dt),
                "reported_at": iso_z(rep_dt),
                "value": int(ctx.rng.choice([1, 2], p=[0.5, 0.5])),
                "rag": "Green",
                "commentary": "Confirmed ATO weekly count within appetite.",
            })
            # KRI-04 (amber=300, red=600)
            ctx.kri_observations.append({
                "obs_id": "",
                "kri_id": "KRI-04",
                "period_end": iso_z(end_dt),
                "reported_at": iso_z(rep_dt),
                "value": round(float(np.clip(195.0 + ctx.rng.normal(0, 12.0), 160.0, 230.0)), 1),
                "rag": "Green",
                "commentary": "Tokenisation vendor latency healthy.",
            })
            # KRI-07 (amber=15, red=25)
            ctx.kri_observations.append({
                "obs_id": "",
                "kri_id": "KRI-07",
                "period_end": iso_z(end_dt),
                "reported_at": iso_z(rep_dt),
                "value": round(float(np.clip(5.0 + ctx.rng.normal(0, 1.5), 1.0, 10.0)), 1),
                "rag": "Green",
                "commentary": "Weekly change success rate healthy.",
            })

    # Routine Effective control tests across D5..D65 (non-scenario controls / pre-scenario checks)
    routine_tests = [
        ("CTL-IAM-01", 6, "Effective", 30, 0, "Sampled step-up logins passed OTP challenge verification."),
        ("CTL-FRD-05", 10, "Effective", 25, 0, "All sampled fraud alerts triaged within 4h threshold."),
        ("CTL-SEC-02", 12, "Effective", 40, 0, "WAF rules blocked credential stuffing probes as designed."),
        ("CTL-CAP-02", 15, "Effective", 20, 0, "Pool utilization alerts verified in staging exercise."),
        ("CTL-CHG-01", 18, "Effective", 25, 0, "All sampled changes had CAB sign-off and PIR notes."),
        ("CTL-REC-01", 20, "Effective", 30, 0, "Daily ledger reconciliation batches balanced without breaks."),
        ("CTL-TPV-01", 14, "Effective", 15, 0, "Vendor SLA latency report reviewed within tolerances."),
        ("CTL-IAM-01", 50, "Effective", 30, 0, "OTP fallback review completed post remediation."),
        ("CTL-SEC-02", 58, "Effective", 40, 0, "Edge bot signatures updated and tested."),
    ]
    for cid, day_num, res, sample_sz, exc, notes in routine_tests:
        t_dt = day_dt(day_num, hour=15)
        ctx.control_tests.append({
            "test_id": "",
            "control_id": cid,
            "test_date": iso_z(t_dt),
            "reported_at": iso_z(t_dt + timedelta(hours=3)),
            "period_start": iso_z(day_dt(max(1, day_num - 7), hour=0)),
            "period_end": iso_z(day_dt(day_num - 1, hour=23, minute=59)),
            "result": res,
            "sample_size": sample_sz,
            "exceptions": exc,
            "tester_notes": notes,
        })
