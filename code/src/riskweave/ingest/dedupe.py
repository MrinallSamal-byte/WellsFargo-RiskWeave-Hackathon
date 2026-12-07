"""Deduplication, versioning, retraction, and near-duplicate complaint checks (PLAN.md §10.2)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Any

from riskweave.db.repositories import RawRepo, SignalRepo
from riskweave.models.common import SourceType
from riskweave.models.records import RawRecord, Signal


def make_signal_id(source_type: SourceType, source_record_id: str) -> str:
    """Stable canonical signal_id matching PLAN.md §10.2: SIG- + base32(sha1)[:10]."""
    digest = hashlib.sha1(f"{source_type}|{source_record_id}".encode("utf-8")).digest()
    token = base64.b32encode(digest).decode("ascii").lower().rstrip("=")[:10]
    return f"SIG-{token}"


def compute_checksum(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def make_raw_id(source_type: SourceType, source_record_id: str, version: int, checksum: str) -> str:
    digest = hashlib.sha1(f"{source_type}|{source_record_id}|{version}|{checksum}".encode("utf-8")).hexdigest()[:16]
    return f"RAW-{digest}"


def is_retracted(status: str | None, resolution_code: str | None, severity_maps: dict[str, Any]) -> bool:
    ret_statuses = {s.lower() for s in severity_maps.get("retracted_statuses", [])}
    ret_res = {s.lower() for s in severity_maps.get("retracted_resolutions", [])}
    if status and status.strip().lower() in ret_statuses:
        return True
    if resolution_code and resolution_code.strip().lower() in ret_res:
        return True
    return False


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def is_near_duplicate_complaint(
    *,
    text: str,
    channel: str,
    event_time: datetime,
    signal_repo: SignalRepo,
    recent_batch: list[Signal],
) -> bool:
    """EC-55: cosine/token similarity >= 0.95 within 1h on the same channel."""
    t_set = _token_set(text)
    if not t_set:
        return False
    since = event_time - timedelta(hours=1)
    candidates = signal_repo.recent_complaints_same_channel(channel, since, event_time) + [
        s for s in recent_batch if s.source_type == SourceType.COMPLAINT and abs((event_time - s.event_time).total_seconds()) <= 3600
    ]
    for other in candidates:
        other_ch = next((f.split(":", 1)[1] for f in other.flags if f.startswith("channel:")), "")
        if channel and other_ch and other_ch != channel:
            continue
        o_set = _token_set(other.description)
        if not o_set:
            continue
        sim = len(t_set & o_set) / ((len(t_set) * len(o_set)) ** 0.5)
        if sim >= 0.95:
            return True
    return False


def resolve_version_action(
    *,
    existing_raws: list[RawRecord],
    new_version: int,
    new_checksum: str,
    new_available_at: datetime,
) -> str:
    """Return 'DUPLICATE' | 'INSERT_NEW' | 'SUPERSEDE' | 'HISTORICAL'."""
    if not existing_raws:
        return "INSERT_NEW"
    for r in existing_raws:
        if r.checksum == new_checksum and r.version == new_version:
            return "DUPLICATE"
    max_existing_ver = max(r.version for r in existing_raws)
    if new_version < max_existing_ver:
        return "HISTORICAL"
    if new_version > max_existing_ver:
        return "SUPERSEDE"
    # Same max version, different checksum
    latest = max(existing_raws, key=lambda r: (r.version, r.available_at))
    if new_available_at >= latest.available_at:
        return "SUPERSEDE"
    return "HISTORICAL"
