"""Audit trail hash-chain verification (PLAN.md §18)."""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import Engine, select

from riskweave.audit.log import GENESIS_HASH, compute_chain_hash
from riskweave.db.schema import audit_log
from riskweave.db.session import get_connection
from riskweave.models.audit import AuditEvent, VerifyResult


def verify_chain(engine: Engine) -> VerifyResult:
    """Recompute and verify every link in the SQLite audit_log hash chain."""
    with get_connection(engine) as conn:
        rows = conn.execute(select(audit_log).order_by(audit_log.c.seq)).mappings().all()

    prev_hash = GENESIS_HASH
    checked = 0
    for expected_seq, row in enumerate(rows, start=1):
        checked += 1
        seq = int(row["seq"])
        payload_hash_stored = str(row["payload_hash"])
        # Also verify payload_json itself wasn't tampered with
        payload_obj = json.loads(row["payload_json"])
        canonical = json.dumps(payload_obj, sort_keys=True, default=str, separators=(",", ":"))
        actual_payload_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        sim_str = str(row["sim_time"] or "")
        expected_hash = compute_chain_hash(
            prev_hash=prev_hash,
            seq=seq,
            event_type=str(row["event_type"]),
            object_id=str(row["object_id"]),
            payload_hash=actual_payload_hash,
            sim_time_str=sim_str,
        )
        if (
            seq != expected_seq
            or str(row["prev_hash"]) != prev_hash
            or payload_hash_stored != actual_payload_hash
            or str(row["hash"]) != expected_hash
        ):
            return VerifyResult(valid=False, checked=checked, first_broken_seq=seq)
        prev_hash = str(row["hash"])

    return VerifyResult(valid=True, checked=checked, first_broken_seq=None)


def verify_events(events: list[AuditEvent]) -> VerifyResult:
    """Verify hash-chain continuity across an ordered list of AuditEvent objects."""
    prev_hash = GENESIS_HASH
    for idx, ev in enumerate(events, start=1):
        payload_json = json.dumps(ev.payload, sort_keys=True, default=str, separators=(",", ":"))
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        sim_str = ev.sim_time.isoformat().replace("+00:00", "Z") if ev.sim_time is not None else ""
        expected_hash = compute_chain_hash(
            prev_hash=prev_hash,
            seq=ev.seq,
            event_type=ev.event_type,
            object_id=ev.object_id,
            payload_hash=payload_hash,
            sim_time_str=sim_str,
        )
        if (
            ev.seq != idx
            or ev.prev_hash != prev_hash
            or ev.payload_hash != payload_hash
            or ev.hash != expected_hash
        ):
            return VerifyResult(valid=False, checked=idx, first_broken_seq=ev.seq)
        prev_hash = ev.hash
    return VerifyResult(valid=True, checked=len(events), first_broken_seq=None)
