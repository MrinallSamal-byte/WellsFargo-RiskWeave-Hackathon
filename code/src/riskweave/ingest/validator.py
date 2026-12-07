"""Hard and soft validation rules for incoming records (PLAN.md §10.2, EC-04..EC-15, EC-53)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from riskweave.models.common import SourceType

MAX_PAYLOAD_BYTES = 64 * 1024
CLOCK_SKEW_TOLERANCE = timedelta(minutes=10)
LATE_THRESHOLD = timedelta(hours=48)

_FALLBACK_DT_FORMATS = (
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%b-%Y",
    "%d-%b-%y %H:%M:%S",
    "%d-%b-%y",
)
_NUMERIC_CLEAN_RE = re.compile(r"^\s*(?:USD|\$|€|£)?\s*([-+]?[\d,]+(?:\.\d+)?)\s*%?\s*$", re.IGNORECASE)


@dataclass
class ValidatedRecord:
    ok: bool
    quarantine_reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    event_time: datetime | None = None
    available_at: datetime | None = None
    event_end: datetime | None = None
    severity: float = 0.5
    metrics: dict[str, float] = field(default_factory=dict)
    entity_refs: dict[str, list[str]] = field(default_factory=dict)


def _parse_timestamp(raw: Any) -> tuple[datetime | None, bool, str | None]:
    if raw is None or str(raw).strip() == "":
        return None, False, "EMPTY"
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=timezone.utc), True, None
        return raw.astimezone(timezone.utc), False, None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        if 1e12 <= val <= 2e13:
            return datetime.fromtimestamp(val / 1000.0, tz=timezone.utc), False, None
        if 1e9 <= val <= 2e10:
            return datetime.fromtimestamp(val, tz=timezone.utc), False, None
        return None, False, "OUT_OF_RANGE_EPOCH"
    s = str(raw).strip()
    if s.isdigit():
        val = float(s)
        if 1e12 <= val <= 2e13:
            return datetime.fromtimestamp(val / 1000.0, tz=timezone.utc), False, None
        if 1e9 <= val <= 2e10:
            return datetime.fromtimestamp(val, tz=timezone.utc), False, None
    if s.upper().endswith((" UTC", " GMT")):
        iso_cand = s[:-4].strip() + "+00:00"
    elif s.endswith("Z"):
        iso_cand = s[:-1] + "+00:00"
    else:
        iso_cand = s
    try:
        dt = datetime.fromisoformat(iso_cand)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc), True, None
        return dt.astimezone(timezone.utc), False, None
    except ValueError:
        pass
    for fmt in _FALLBACK_DT_FORMATS:
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return dt, True, None
        except ValueError:
            continue
    return None, False, f"Invalid timestamp format: {s[:40]}"


def _parse_numeric_metric(raw_val: Any) -> float:
    if isinstance(raw_val, bool):
        raise ValueError("boolean metric not numeric")
    if isinstance(raw_val, (int, float)):
        return float(raw_val)
    s = str(raw_val).strip()
    m = _NUMERIC_CLEAN_RE.match(s)
    if m:
        return float(m.group(1).replace(",", ""))
    return float(s)


def _compute_severity(
    source_type: SourceType,
    severity_raw: str | None,
    severity_map_name: str,
    metrics: dict[str, float],
    severity_maps: dict[str, Any],
) -> tuple[float, bool]:
    if source_type == SourceType.ORE:
        loss = float(metrics.get("gross_loss_amount", 0.0) or 0.0)
        if loss > 0.0:
            return min(1.0, round(0.3 + math.log10(max(1.0, loss)) / 6.0, 4)), False
        return 0.3, False

    maps = severity_maps.get("maps", {})
    table = maps.get(severity_map_name, {})
    if severity_raw is not None:
        key = severity_raw.strip().lower()
        if key in table:
            return float(table[key]), False
    if "default" in table:
        return float(table["default"]), severity_raw is not None
    return 0.5, True


def validate_mapped_record(
    mapped: dict[str, Any],
    source_type: SourceType,
    *,
    sim_now: datetime,
    sim_end: datetime,
    known_entity_ids: set[str],
    severity_maps: dict[str, Any],
    from_api: bool = False,
    entity_aliases: dict[str, str] | None = None,
) -> ValidatedRecord:
    """Apply PLAN.md §10.2 hard (quarantine) and soft (flag) rules to a mapped record."""
    hard: list[str] = []
    flags: list[str] = []

    if not mapped.get("source_record_id"):
        hard.append("MISSING_ID")

    try:
        raw_bytes = len(json.dumps(mapped["payload"], default=str).encode("utf-8"))
        if raw_bytes > MAX_PAYLOAD_BYTES:
            hard.append("PAYLOAD_TOO_LARGE")
    except Exception:  # noqa: BLE001
        hard.append("UNSERIALIZABLE_PAYLOAD")

    ev_dt, ev_naive, ev_err = _parse_timestamp(mapped.get("event_time_raw"))
    if ev_dt is None:
        hard.append(f"UNPARSEABLE_EVENT_TIME:{ev_err}")
    elif ev_naive:
        flags.append("NAIVE_TIMESTAMP")

    avail_raw = mapped.get("available_at_raw")
    avail_dt, av_naive, av_err = _parse_timestamp(avail_raw)
    if avail_raw in (None, ""):
        if ev_dt is not None:
            avail_dt = sim_now if from_api else ev_dt
            flags.append("AVAILABLE_AT_DEFAULTED" if from_api else "MISSING_AVAILABLE_AT")
    elif avail_dt is None:
        hard.append(f"UNPARSEABLE_AVAILABLE_AT:{av_err}")
    elif av_naive:
        flags.append("NAIVE_TIMESTAMP")

    if from_api and avail_dt is not None and avail_dt > sim_now:
        avail_dt = sim_now
        if "AVAILABLE_AT_DEFAULTED" not in flags:
            flags.append("AVAILABLE_AT_DEFAULTED")

    end_dt: datetime | None = None
    if mapped.get("event_end_raw") not in (None, ""):
        end_dt, end_naive, end_err = _parse_timestamp(mapped.get("event_end_raw"))
        if end_dt is None:
            flags.append(f"UNPARSEABLE_EVENT_END:{end_err}")
        elif end_naive and "NAIVE_TIMESTAMP" not in flags:
            flags.append("NAIVE_TIMESTAMP")

    is_planned_type = source_type in (SourceType.CHANGE, SourceType.BUSINESS_EVENT)

    if ev_dt is not None:
        if ev_dt > sim_end:
            hard.append("EVENT_AFTER_SIM_END")
        if not is_planned_type and ev_dt > sim_now + timedelta(days=1):
            hard.append("FUTURE_EVENT")

    if ev_dt is not None and avail_dt is not None:
        if avail_dt < ev_dt:
            skew = ev_dt - avail_dt
            if is_planned_type:
                flags.append("PLANNED_EVENT")
            elif skew <= CLOCK_SKEW_TOLERANCE:
                avail_dt = ev_dt
                flags.append("CLOCK_SKEW_CLAMPED")
            elif skew > timedelta(days=1):
                hard.append("EVENT_AFTER_AVAILABLE_AT")
            else:
                avail_dt = ev_dt
                flags.append("BACKDATED")

    if ev_dt is not None and avail_dt is not None and (avail_dt - ev_dt) > LATE_THRESHOLD:
        flags.append("LATE_ARRIVAL")

    # Metrics numeric sanity (supports formatted numbers/currency such as "$125,000.00" or "12.5%")
    clean_metrics: dict[str, float] = {}
    for mkey, raw_val in (mapped.get("metrics_raw") or {}).items():
        try:
            fval = _parse_numeric_metric(raw_val)
        except (TypeError, ValueError):
            hard.append(f"NON_NUMERIC_METRIC:{mkey}")
            continue
        if math.isnan(fval) or math.isinf(fval):
            hard.append(f"INVALID_METRIC_NAN_INF:{mkey}")
            continue
        if mkey in {"gross_loss_amount", "recovery_amount"} and fval < 0:
            fval = abs(fval)
            flags.append("NEGATIVE_LOSS_CLAMPED")
        clean_metrics[mkey] = fval

    if not mapped.get("title") and not mapped.get("description"):
        flags.append("EMPTY_TEXT")
    elif not mapped.get("description"):
        flags.append("EMPTY_DESCRIPTION")

    # Check entity references against known reference data and normalize display-name / case aliases (EC-09)
    aliases = entity_aliases or {}
    entity_refs: dict[str, list[str]] = {}
    for rtype, ids in (mapped.get("entity_refs") or {}).items():
        resolved_list: list[str] = []
        seen_eids: set[str] = set()
        for raw_eid in ids:
            canon = raw_eid
            if canon not in known_entity_ids and aliases:
                canon = aliases.get(raw_eid.strip().lower(), raw_eid)
            if canon not in seen_eids:
                seen_eids.add(canon)
                resolved_list.append(canon)
            if rtype != "change" and known_entity_ids and canon not in known_entity_ids:
                if "UNRESOLVED_ENTITY" not in flags:
                    flags.append("UNRESOLVED_ENTITY")
        if resolved_list:
            entity_refs[rtype] = resolved_list

    severity, unknown_sev = _compute_severity(
        source_type,
        mapped.get("severity_raw"),
        mapped.get("severity_map_name", ""),
        clean_metrics,
        severity_maps,
    )
    if unknown_sev:
        flags.append("UNKNOWN_SEVERITY")

    if mapped.get("channel"):
        flags.append(f"channel:{mapped['channel']}")

    return ValidatedRecord(
        ok=(len(hard) == 0),
        quarantine_reasons=hard,
        flags=flags,
        event_time=ev_dt,
        available_at=avail_dt,
        event_end=end_dt,
        severity=severity,
        metrics=clean_metrics,
        entity_refs=entity_refs,
    )
