"""Reference enterprise data tables for Meridian Digital Bank (PLAN.md §9.1)."""

from __future__ import annotations

from typing import Any


def build_reference_tables() -> dict[str, list[dict[str, Any]]]:
    """Return all 12 reference CSV tables matching PLAN.md §9.1 and §9.2."""
    org_units = [
        {"org_unit_id": "OU-DPO", "name": "Digital Payments Operations"},
        {"org_unit_id": "OU-FRO", "name": "Fraud Operations"},
        {"org_unit_id": "OU-CSO", "name": "Cyber Security Operations"},
        {"org_unit_id": "OU-PLE", "name": "Platform Engineering"},
        {"org_unit_id": "OU-CXS", "name": "Customer Experience & Support"},
        {"org_unit_id": "OU-TPM", "name": "Third-Party Management"},
        {"org_unit_id": "OU-FIN", "name": "Finance Operations"},
    ]

    applications = [
        {"app_id": "APP-MOB", "name": "Mobile Banking App", "criticality": 1, "tier": "tier-1", "owner_ou": "OU-DPO", "notes": "uses device-fingerprint SDK"},
        {"app_id": "APP-WEB", "name": "Online Banking Web", "criticality": 2, "tier": "tier-1", "owner_ou": "OU-DPO", "notes": "retail web portal"},
        {"app_id": "APP-IAM", "name": "Identity & Authentication Service", "criticality": 1, "tier": "tier-0", "owner_ou": "OU-CSO", "notes": "step-up OTP"},
        {"app_id": "APP-FRD", "name": "Fraud Decisioning Engine", "criticality": 1, "tier": "tier-0", "owner_ou": "OU-FRO", "notes": "rules + model"},
        {"app_id": "APP-P2P", "name": "P2P Transfer Service", "criticality": 1, "tier": "tier-1", "owner_ou": "OU-DPO", "notes": "real-time transfers"},
        {"app_id": "APP-PGW", "name": "Payment Gateway", "criticality": 1, "tier": "tier-0", "owner_ou": "OU-PLE", "notes": "DB connection pool"},
        {"app_id": "APP-CRD", "name": "Card Processing Service", "criticality": 1, "tier": "tier-1", "owner_ou": "OU-DPO", "notes": "tokenisation via vendor"},
        {"app_id": "APP-LDG", "name": "Ledger & Settlement", "criticality": 1, "tier": "tier-0", "owner_ou": "OU-FIN", "notes": "nightly + intraday postings"},
        {"app_id": "APP-NTF", "name": "Notification Service", "criticality": 3, "tier": "tier-2", "owner_ou": "OU-PLE", "notes": "SMS/email/push"},
        {"app_id": "APP-MKT", "name": "Marketing Campaign Platform", "criticality": 4, "tier": "tier-3", "owner_ou": "OU-CXS", "notes": "campaigns and promos"},
        {"app_id": "APP-CRM", "name": "Customer Support CRM", "criticality": 3, "tier": "tier-2", "owner_ou": "OU-CXS", "notes": "complaints system of record"},
    ]

    app_dependencies = [
        {"from_id": "APP-MOB", "to_id": "APP-IAM", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-MOB", "to_id": "APP-P2P", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-MOB", "to_id": "VND-DSL", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-WEB", "to_id": "APP-IAM", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-WEB", "to_id": "APP-P2P", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-P2P", "to_id": "APP-FRD", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-P2P", "to_id": "APP-PGW", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-P2P", "to_id": "APP-LDG", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-CRD", "to_id": "APP-FRD", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-CRD", "to_id": "VND-TKV", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-CRD", "to_id": "APP-PGW", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-PGW", "to_id": "APP-LDG", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-PGW", "to_id": "VND-CLD", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-IAM", "to_id": "APP-NTF", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-IAM", "to_id": "VND-SMS", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-NTF", "to_id": "VND-SMS", "dependency_type": "DEPENDS_ON"},
        {"from_id": "APP-MKT", "to_id": "APP-NTF", "dependency_type": "DEPENDS_ON"},
    ]

    processes = [
        {"process_id": "PRC-LOGIN", "name": "Customer authentication", "criticality": 1},
        {"process_id": "PRC-P2P", "name": "P2P transfers", "criticality": 1},
        {"process_id": "PRC-CARD", "name": "Card payment authorisation", "criticality": 1},
        {"process_id": "PRC-SETTLE", "name": "Settlement & reconciliation", "criticality": 1},
        {"process_id": "PRC-DISPUTE", "name": "Disputes & refunds", "criticality": 2},
        {"process_id": "PRC-PROMO", "name": "Promotions & campaigns", "criticality": 4},
    ]

    app_process_map = [
        {"app_id": "APP-MOB", "process_id": "PRC-LOGIN"},
        {"app_id": "APP-WEB", "process_id": "PRC-LOGIN"},
        {"app_id": "APP-IAM", "process_id": "PRC-LOGIN"},
        {"app_id": "APP-MOB", "process_id": "PRC-P2P"},
        {"app_id": "APP-P2P", "process_id": "PRC-P2P"},
        {"app_id": "APP-FRD", "process_id": "PRC-P2P"},
        {"app_id": "APP-PGW", "process_id": "PRC-P2P"},
        {"app_id": "APP-CRD", "process_id": "PRC-CARD"},
        {"app_id": "APP-FRD", "process_id": "PRC-CARD"},
        {"app_id": "APP-PGW", "process_id": "PRC-CARD"},
        {"app_id": "APP-LDG", "process_id": "PRC-SETTLE"},
        {"app_id": "APP-PGW", "process_id": "PRC-SETTLE"},
        {"app_id": "APP-CRM", "process_id": "PRC-DISPUTE"},
        {"app_id": "APP-LDG", "process_id": "PRC-DISPUTE"},
        {"app_id": "APP-MKT", "process_id": "PRC-PROMO"},
        {"app_id": "APP-NTF", "process_id": "PRC-PROMO"},
    ]

    vendors = [
        {"vendor_id": "VND-SMS", "name": "SwiftText Messaging", "service": "SMS/OTP delivery", "criticality": 1},
        {"vendor_id": "VND-TKV", "name": "VaultCore Tokenization", "service": "Card tokenisation", "criticality": 1},
        {"vendor_id": "VND-DSL", "name": "DeviceSig Labs", "service": "Device-fingerprint SDK", "criticality": 2},
        {"vendor_id": "VND-CLD", "name": "NimbusCloud Hosting", "service": "Cloud infrastructure", "criticality": 1},
    ]

    risk_themes = [
        {"theme_id": "RT-EXTFRAUD", "name": "External Fraud", "description": "Unauthorised transactions, account takeover, and card fraud", "appetite": "Low"},
        {"theme_id": "RT-AVAIL", "name": "Service Availability & Resilience", "description": "Outages, latency degradation, and capacity exhaustion", "appetite": "Low"},
        {"theme_id": "RT-TPV", "name": "Third-Party Dependency", "description": "Vendor outages, SLA breaches, and upstream service failures", "appetite": "Medium"},
        {"theme_id": "RT-CHANGE", "name": "Change & Release Management", "description": "Defective software releases and misconfigurations", "appetite": "Medium"},
        {"theme_id": "RT-DATA", "name": "Processing Accuracy & Data Integrity", "description": "Ledger consistency, reconciliation accuracy, and posting integrity", "appetite": "Low"},
    ]

    failure_modes = [
        {
            "fm_id": "FM-ATO",
            "theme_id": "RT-EXTFRAUD",
            "name": "Account Takeover",
            "description": "Account takeover enabled by weakened authentication, device binding or fraud-rule coverage, leading to unauthorised transfers",
            "keywords": "account takeover;credential stuffing;device binding;OTP;step-up;unrecognised transfer;new device login;velocity rule;deviceId;email fallback",
            "typical_signals": "SECURITY_ALERT;CONTROL_TEST;DEFECT;COMPLAINT;ORE;ISSUE;KRI",
        },
        {
            "fm_id": "FM-CNP",
            "theme_id": "RT-EXTFRAUD",
            "name": "Card-Not-Present Fraud",
            "description": "Card-not-present fraud via automated card testing or BIN enumeration attacks",
            "keywords": "card testing;BIN attack;CNP;many small authorisations;declined CVV;ecommerce fraud",
            "typical_signals": "SECURITY_ALERT;COMPLAINT;ORE;KRI",
        },
        {
            "fm_id": "FM-CAP",
            "theme_id": "RT-AVAIL",
            "name": "Capacity Exhaustion",
            "description": "Capacity exhaustion and resource saturation causing connection pool depletion, timeouts and failed payments",
            "keywords": "connection pool;saturation;timeout;504;latency;autoscaling;throttling;queue depth;db pool;exhausted",
            "typical_signals": "TELEMETRY;INCIDENT;CONTROL_TEST;CHANGE;KRI;DEFECT",
        },
        {
            "fm_id": "FM-CHG",
            "theme_id": "RT-CHANGE",
            "name": "Defective Change or Release",
            "description": "Defective production release or configuration change causing functional or performance regression",
            "keywords": "release;deployment;config change;regression;rollback;hotfix;post-implementation",
            "typical_signals": "CHANGE;DEFECT;INCIDENT;KRI",
        },
        {
            "fm_id": "FM-TPV",
            "theme_id": "RT-TPV",
            "name": "Third-Party Vendor Degradation",
            "description": "Degradation or outage of a critical external vendor service impacting payment or messaging flows",
            "keywords": "vendor;third party;SLA;tokenisation;provider outage;upstream latency;vendor notice",
            "typical_signals": "KRI;INCIDENT;BUSINESS_EVENT;CONTROL_TEST;ISSUE",
        },
        {
            "fm_id": "FM-DDOS",
            "theme_id": "RT-AVAIL",
            "name": "Volumetric or Application DDoS",
            "description": "Volumetric or application-layer bot flood degrading edge availability",
            "keywords": "DDoS;flood;bot traffic;WAF;rate limit;edge saturation",
            "typical_signals": "SECURITY_ALERT;INCIDENT;TELEMETRY",
        },
    ]

    controls = [
        {"control_id": "CTL-IAM-01", "name": "Step-up OTP for high-risk logins", "control_type": "preventive", "frequency_days": 30, "owner_ou": "OU-CSO"},
        {"control_id": "CTL-FRD-03", "name": "Device binding & P2P velocity rule", "control_type": "preventive", "frequency_days": 14, "owner_ou": "OU-FRO"},
        {"control_id": "CTL-FRD-05", "name": "Fraud alert triage within 4h", "control_type": "detective", "frequency_days": 14, "owner_ou": "OU-FRO"},
        {"control_id": "CTL-SEC-02", "name": "Credential-stuffing / bot detection (WAF)", "control_type": "detective", "frequency_days": 30, "owner_ou": "OU-CSO"},
        {"control_id": "CTL-CAP-01", "name": "Gateway autoscaling policy", "control_type": "preventive", "frequency_days": 30, "owner_ou": "OU-PLE"},
        {"control_id": "CTL-CAP-02", "name": "DB pool saturation alerting", "control_type": "detective", "frequency_days": 30, "owner_ou": "OU-PLE"},
        {"control_id": "CTL-CHG-01", "name": "Change approval & post-implementation review", "control_type": "preventive", "frequency_days": 30, "owner_ou": "OU-PLE"},
        {"control_id": "CTL-TPV-01", "name": "Vendor SLA monitoring", "control_type": "detective", "frequency_days": 14, "owner_ou": "OU-TPM"},
        {"control_id": "CTL-REC-01", "name": "Daily ledger reconciliation", "control_type": "detective", "frequency_days": 7, "owner_ou": "OU-FIN"},
    ]

    control_mappings = [
        {"control_id": "CTL-IAM-01", "target_id": "FM-ATO", "relation": "MITIGATES"},
        {"control_id": "CTL-IAM-01", "target_id": "APP-IAM", "relation": "OPERATES_ON"},
        {"control_id": "CTL-FRD-03", "target_id": "FM-ATO", "relation": "MITIGATES"},
        {"control_id": "CTL-FRD-03", "target_id": "APP-FRD", "relation": "OPERATES_ON"},
        {"control_id": "CTL-FRD-05", "target_id": "FM-ATO", "relation": "MITIGATES"},
        {"control_id": "CTL-FRD-05", "target_id": "FM-CNP", "relation": "MITIGATES"},
        {"control_id": "CTL-FRD-05", "target_id": "APP-FRD", "relation": "OPERATES_ON"},
        {"control_id": "CTL-SEC-02", "target_id": "FM-ATO", "relation": "MITIGATES"},
        {"control_id": "CTL-SEC-02", "target_id": "FM-DDOS", "relation": "MITIGATES"},
        {"control_id": "CTL-SEC-02", "target_id": "APP-IAM", "relation": "OPERATES_ON"},
        {"control_id": "CTL-SEC-02", "target_id": "APP-WEB", "relation": "OPERATES_ON"},
        {"control_id": "CTL-CAP-01", "target_id": "FM-CAP", "relation": "MITIGATES"},
        {"control_id": "CTL-CAP-01", "target_id": "APP-PGW", "relation": "OPERATES_ON"},
        {"control_id": "CTL-CAP-02", "target_id": "FM-CAP", "relation": "MITIGATES"},
        {"control_id": "CTL-CAP-02", "target_id": "APP-PGW", "relation": "OPERATES_ON"},
        {"control_id": "CTL-CHG-01", "target_id": "FM-CHG", "relation": "MITIGATES"},
        {"control_id": "CTL-TPV-01", "target_id": "FM-TPV", "relation": "MITIGATES"},
        {"control_id": "CTL-TPV-01", "target_id": "APP-CRD", "relation": "OPERATES_ON"},
        {"control_id": "CTL-REC-01", "target_id": "RT-DATA", "relation": "MITIGATES"},
        {"control_id": "CTL-REC-01", "target_id": "APP-LDG", "relation": "OPERATES_ON"},
    ]
    for app in applications:
        control_mappings.append(
            {"control_id": "CTL-CHG-01", "target_id": app["app_id"], "relation": "OPERATES_ON"}
        )

    kri_definitions = [
        {"kri_id": "KRI-01", "name": "Confirmed account-takeover cases", "unit": "count/week", "direction": "up_is_bad", "amber": 4.0, "red": 10.0, "frequency": "weekly", "monitors": "FM-ATO"},
        {"kri_id": "KRI-02", "name": "Fraud alerts untriaged > 4h", "unit": "count/day", "direction": "up_is_bad", "amber": 50.0, "red": 120.0, "frequency": "daily", "monitors": "CTL-FRD-05"},
        {"kri_id": "KRI-03", "name": "Payment gateway p95 latency", "unit": "ms/day", "direction": "up_is_bad", "amber": 800.0, "red": 1500.0, "frequency": "daily", "monitors": "FM-CAP;APP-PGW"},
        {"kri_id": "KRI-04", "name": "Tokenisation vendor p95 latency", "unit": "ms/week", "direction": "up_is_bad", "amber": 300.0, "red": 600.0, "frequency": "weekly", "monitors": "FM-TPV;VND-TKV"},
        {"kri_id": "KRI-05", "name": "Ledger reconciliation breaks", "unit": "count/day", "direction": "up_is_bad", "amber": 5.0, "red": 20.0, "frequency": "daily", "monitors": "CTL-REC-01"},
        {"kri_id": "KRI-06", "name": "Failed login rate", "unit": "pct/day", "direction": "up_is_bad", "amber": 4.0, "red": 8.0, "frequency": "daily", "monitors": "FM-ATO;APP-IAM"},
        {"kri_id": "KRI-07", "name": "Change failure rate", "unit": "pct/week", "direction": "up_is_bad", "amber": 15.0, "red": 25.0, "frequency": "weekly", "monitors": "FM-CHG"},
    ]

    metric_definitions: list[dict[str, Any]] = []
    # Core apps get core telemetry; keep rows concise (~110k total across 70*24=1680 hours)
    # 11 apps * 4 generic metrics = 44 series; + 7 specific = 51 series * 1680 = 85,680 rows (< 5 MB!)
    for app in applications:
        aid = app["app_id"]
        req_base = 4200.0 if app["criticality"] == 1 else (2200.0 if app["criticality"] == 2 else 800.0)
        lat_base = 180.0 if aid == "APP-PGW" else (140.0 if app["criticality"] == 1 else 110.0)
        metric_definitions.extend([
            {"metric_id": "request_count", "app_id": aid, "unit": "count/h", "direction": "up_is_bad", "baseline_mean": req_base, "baseline_std": req_base * 0.08, "min_mad": 20.0, "min_val": 0.0, "max_val": 500000.0},
            {"metric_id": "error_rate_pct", "app_id": aid, "unit": "pct", "direction": "up_is_bad", "baseline_mean": 0.25, "baseline_std": 0.08, "min_mad": 0.05, "min_val": 0.0, "max_val": 100.0},
            {"metric_id": "latency_p95_ms", "app_id": aid, "unit": "ms", "direction": "up_is_bad", "baseline_mean": lat_base, "baseline_std": 14.0, "min_mad": 10.0, "min_val": 1.0, "max_val": 60000.0},
            {"metric_id": "cpu_pct", "app_id": aid, "unit": "pct", "direction": "up_is_bad", "baseline_mean": 34.0, "baseline_std": 4.5, "min_mad": 2.0, "min_val": 0.0, "max_val": 100.0},
        ])

    metric_definitions.extend([
        {"metric_id": "device_fp_null_rate_pct", "app_id": "APP-MOB", "unit": "pct", "direction": "up_is_bad", "baseline_mean": 0.30, "baseline_std": 0.08, "min_mad": 0.05, "min_val": 0.0, "max_val": 100.0},
        {"metric_id": "db_pool_utilization_pct", "app_id": "APP-PGW", "unit": "pct", "direction": "up_is_bad", "baseline_mean": 42.0, "baseline_std": 4.0, "min_mad": 2.5, "min_val": 0.0, "max_val": 100.0},
        {"metric_id": "token_call_error_pct", "app_id": "APP-CRD", "unit": "pct", "direction": "up_is_bad", "baseline_mean": 0.20, "baseline_std": 0.06, "min_mad": 0.05, "min_val": 0.0, "max_val": 100.0},
        {"metric_id": "otp_delivery_success_pct", "app_id": "APP-IAM", "unit": "pct", "direction": "down_is_bad", "baseline_mean": 99.2, "baseline_std": 0.25, "min_mad": 0.2, "min_val": 0.0, "max_val": 100.0},
        {"metric_id": "login_attempts", "app_id": "APP-IAM", "unit": "count/h", "direction": "up_is_bad", "baseline_mean": 3800.0, "baseline_std": 280.0, "min_mad": 50.0, "min_val": 0.0, "max_val": 500000.0},
        {"metric_id": "duplicate_postings", "app_id": "APP-LDG", "unit": "count/h", "direction": "up_is_bad", "baseline_mean": 0.15, "baseline_std": 0.35, "min_mad": 0.25, "min_val": 0.0, "max_val": 10000.0},
        {"metric_id": "refund_count", "app_id": "APP-LDG", "unit": "count/h", "direction": "up_is_bad", "baseline_mean": 4.0, "baseline_std": 1.4, "min_mad": 1.0, "min_val": 0.0, "max_val": 10000.0},
    ])

    return {
        "org_units": org_units,
        "applications": applications,
        "app_dependencies": app_dependencies,
        "processes": processes,
        "app_process_map": app_process_map,
        "vendors": vendors,
        "risk_themes": risk_themes,
        "failure_modes": failure_modes,
        "controls": controls,
        "control_mappings": control_mappings,
        "kri_definitions": kri_definitions,
        "metric_definitions": metric_definitions,
    }
