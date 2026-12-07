"""Tamper-evident hash-chained audit trail backed by SQLite (PLAN.md §18)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, and_, desc, func, select

from riskweave.db.schema import audit_log
from riskweave.db.session import get_connection
from riskweave.models.audit import AuditEvent
from riskweave.models.common import ensure_utc, serialize_utc

GENESIS_HASH = "0" * 64


def compute_payload_hash(payload: dict[str, Any]) -> tuple[str, str]:
    """Serialize payload canonically and return (payload_json, sha256_hex)."""
    payload_json = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return payload_json, hashlib.sha256(payload_json.encode("utf-8")).hexdigest()


def compute_chain_hash(
    *,
    prev_hash: str,
    seq: int,
    event_type: str,
    object_id: str,
    payload_hash: str,
    sim_time_str: str,
) -> str:
    """Compute SHA-256 chain link matching PLAN.md §18."""
    raw = f"{prev_hash}|{seq}|{event_type}|{object_id}|{payload_hash}|{sim_time_str}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SQLiteAuditLog:
    """Append-only hash-chained audit log persisted in SQLite."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def append(
        self,
        event_type: str,
        *,
        object_type: str,
        object_id: str,
        payload: dict[str, Any],
        actor: str = "system",
        sim_time: datetime | None = None,
    ) -> int:
        wall_str = serialize_utc(datetime.now(timezone.utc))
        sim_str = serialize_utc(ensure_utc(sim_time)) if sim_time is not None else ""
        payload_json, payload_hash = compute_payload_hash(payload)

        with get_connection(self.engine, write=True) as conn:
            last = conn.execute(
                select(audit_log.c.seq, audit_log.c.hash).order_by(desc(audit_log.c.seq)).limit(1)
            ).first()
            if last is None:
                next_seq = 1
                prev_hash = GENESIS_HASH
            else:
                next_seq = int(last[0]) + 1
                prev_hash = str(last[1])

            entry_hash = compute_chain_hash(
                prev_hash=prev_hash,
                seq=next_seq,
                event_type=event_type,
                object_id=object_id,
                payload_hash=payload_hash,
                sim_time_str=sim_str,
            )
            conn.execute(
                audit_log.insert(),
                {
                    "seq": next_seq,
                    "wall_time": wall_str,
                    "sim_time": sim_str if sim_str else None,
                    "event_type": event_type,
                    "actor": actor,
                    "object_type": object_type,
                    "object_id": object_id,
                    "payload_json": payload_json,
                    "payload_hash": payload_hash,
                    "prev_hash": prev_hash,
                    "hash": entry_hash,
                },
            )
            return next_seq

    def query(
        self,
        *,
        object_id: str | None = None,
        event_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 500,
        latest: bool = False,
        min_seq: int | None = None,
    ) -> list[AuditEvent]:
        """Filtered entries, oldest first; with ``latest`` the newest ``limit`` entries, newest first.

        ``min_seq`` keeps entries from that sequence number on (e.g. the current replay, from its SIM_RESET)."""
        stmt = select(audit_log).order_by(desc(audit_log.c.seq) if latest else audit_log.c.seq)
        filters = []
        if min_seq is not None:
            filters.append(audit_log.c.seq >= min_seq)
        if object_id:
            filters.append(audit_log.c.object_id == object_id)
        if event_type:
            filters.append(audit_log.c.event_type == event_type)
        if since is not None:
            filters.append(audit_log.c.sim_time >= serialize_utc(since))
        if until is not None:
            filters.append(audit_log.c.sim_time <= serialize_utc(until))
        if filters:
            stmt = stmt.where(and_(*filters))
        if limit > 0:
            stmt = stmt.limit(limit)
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_event(r) for r in rows]

    def last_seq(self, event_type: str) -> int | None:
        """Sequence number of the newest entry of this type, e.g. the SIM_RESET that started the current replay."""
        stmt = select(func.max(audit_log.c.seq)).where(audit_log.c.event_type == event_type)
        with get_connection(self.engine) as conn:
            val = conn.execute(stmt).scalar()
        return int(val) if val is not None else None

    def grouped_counts(self, min_seq: int | None = None) -> list[tuple[str, str, str, int]]:
        """Entry counts per (sim day, event type, actor), for the audit charts (PLAN.md §22); from ``min_seq`` on if given."""
        day = func.substr(audit_log.c.sim_time, 1, 10)
        stmt = select(day, audit_log.c.event_type, audit_log.c.actor, func.count())
        if min_seq is not None:
            stmt = stmt.where(audit_log.c.seq >= min_seq)
        stmt = (
            stmt.group_by(day, audit_log.c.event_type, audit_log.c.actor)
            .order_by(day, audit_log.c.event_type, audit_log.c.actor)
        )
        with get_connection(self.engine) as conn:
            return [(str(d or ""), str(t), str(a), int(n)) for d, t, a, n in conn.execute(stmt).all()]

    def export_jsonl(self) -> str:
        events = self.query(limit=0)
        return "\n".join(ev.model_dump_json() for ev in events) + ("\n" if events else "")

    def _row_to_event(self, r: Any) -> AuditEvent:
        return AuditEvent(
            seq=int(r["seq"]),
            wall_time=ensure_utc(r["wall_time"]),
            sim_time=ensure_utc(r["sim_time"]) if r["sim_time"] else None,
            event_type=r["event_type"],
            actor=r["actor"],
            object_type=r["object_type"],
            object_id=r["object_id"],
            payload=json.loads(r["payload_json"]),
            payload_hash=r["payload_hash"],
            prev_hash=r["prev_hash"],
            hash=r["hash"],
        )


# Keep M0 compatibility export
class InMemoryAuditStub:
    """In-memory hash-chained audit helper for unit/stub tests without DB."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []
        self._prev_hash = GENESIS_HASH

    def append(
        self,
        event_type: str,
        *,
        object_type: str,
        object_id: str,
        payload: dict[str, Any],
        actor: str = "system",
        sim_time: datetime | None = None,
    ) -> int:
        seq = len(self._events) + 1
        _, payload_hash = compute_payload_hash(payload)
        sim_str = serialize_utc(ensure_utc(sim_time)) if sim_time is not None else ""
        entry_hash = compute_chain_hash(
            prev_hash=self._prev_hash,
            seq=seq,
            event_type=event_type,
            object_id=object_id,
            payload_hash=payload_hash,
            sim_time_str=sim_str,
        )
        event = AuditEvent(
            seq=seq,
            wall_time=datetime.now(timezone.utc),
            sim_time=ensure_utc(sim_time) if sim_time is not None else None,
            event_type=event_type,
            actor=actor,
            object_type=object_type,
            object_id=object_id,
            payload=payload,
            payload_hash=payload_hash,
            prev_hash=self._prev_hash,
            hash=entry_hash,
        )
        self._prev_hash = entry_hash
        self._events.append(event)
        return seq

    def list_events(self) -> list[AuditEvent]:
        return list(self._events)
