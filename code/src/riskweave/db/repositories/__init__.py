"""SQLite repositories for RiskWeave (PLAN.md §20, AGENTS.md §4)."""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import Engine, and_, desc, func, select

from riskweave.db.schema import (
    episode,
    eval_run,
    hypothesis,
    insight,
    insight_version,
    llm_call,
    raw_record,
    reference_entity,
    review_action,
    score_snapshot,
    signal,
    sim_state,
    timeseries_point,
)
from riskweave.db.session import get_connection
from riskweave.models.common import (
    ActorRole,
    EntityType,
    HypothesisState,
    InsightKind,
    ReviewActionType,
    ReviewStatus,
    SourceType,
    ensure_utc,
    serialize_utc,
)
from riskweave.models.detection import (
    FeatureContribution,
    HypothesisSnapshot,
    UncertaintyReason,
)
from riskweave.models.insight import Insight
from riskweave.models.records import Entity, RawRecord, Signal, TimeseriesPoint
from riskweave.models.review import ReviewAction
from riskweave.models.temporal import EpisodeSummary


def _json_dump(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))


class ReferenceRepo:
    """Reads and writes reference enterprise and taxonomy entities."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def replace_all(self, entities: list[Entity], source_file: str = "reference") -> None:
        now_str = serialize_utc(datetime.now(timezone.utc))
        rows = [
            {
                "entity_id": e.entity_id,
                "entity_type": str(e.entity_type),
                "name": e.name,
                "attributes_json": _json_dump(e.attributes),
                "source_file": source_file,
                "loaded_at": now_str,
            }
            for e in entities
        ]
        with get_connection(self.engine, write=True) as conn:
            conn.execute(reference_entity.delete())
            if rows:
                conn.execute(reference_entity.insert(), rows)

    def get(self, entity_id: str) -> Entity | None:
        with get_connection(self.engine) as conn:
            row = conn.execute(
                select(reference_entity).where(reference_entity.c.entity_id == entity_id)
            ).mappings().first()
        if row is None:
            return None
        return Entity(
            entity_id=row["entity_id"],
            entity_type=EntityType(row["entity_type"]),
            name=row["name"],
            attributes=json.loads(row["attributes_json"]),
        )

    def list_all(self, entity_type: EntityType | str | None = None) -> list[Entity]:
        stmt = select(reference_entity).order_by(reference_entity.c.entity_id)
        if entity_type is not None:
            stmt = stmt.where(reference_entity.c.entity_type == str(entity_type))
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [
            Entity(
                entity_id=r["entity_id"],
                entity_type=EntityType(r["entity_type"]),
                name=r["name"],
                attributes=json.loads(r["attributes_json"]),
            )
            for r in rows
        ]

    def all_ids(self) -> set[str]:
        with get_connection(self.engine) as conn:
            rows = conn.execute(select(reference_entity.c.entity_id)).all()
        return {r[0] for r in rows}


class RawRepo:
    """Stores immutable RawRecord rows and resolves dedupe/version lookups."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def insert(self, rec: RawRecord, flags: list[str] | None = None) -> None:
        row = {
            "raw_id": rec.raw_id,
            "source_type": str(rec.source_type),
            "source_system": rec.source_system,
            "source_record_id": rec.source_record_id,
            "version": rec.version,
            "payload_json": _json_dump(rec.payload),
            "event_time": serialize_utc(rec.event_time),
            "available_at": serialize_utc(rec.available_at),
            "ingested_tick": serialize_utc(rec.ingested_tick),
            "checksum": rec.checksum,
            "status": rec.status,
            "quarantine_reasons_json": _json_dump(rec.quarantine_reasons),
            "flags_json": _json_dump(flags or []),
        }
        # raw_id is a hash of source, record id, version and content, so a second copy is the same row. A repeated
        # broken row changes nothing; a row accepted after having been set aside takes the earlier entry's place.
        conflict = "OR IGNORE" if rec.status == "QUARANTINED" else "OR REPLACE"
        with get_connection(self.engine, write=True) as conn:
            conn.execute(raw_record.insert().prefix_with(conflict), row)

    def mark_superseded(self, source_type: str, source_record_id: str, exclude_raw_id: str) -> None:
        with get_connection(self.engine, write=True) as conn:
            conn.execute(
                raw_record.update()
                .where(
                    and_(
                        raw_record.c.source_type == source_type,
                        raw_record.c.source_record_id == source_record_id,
                        raw_record.c.raw_id != exclude_raw_id,
                        raw_record.c.status == "ACCEPTED",
                    )
                )
                .values(status="SUPERSEDED")
            )

    def find_by_key(self, source_type: str, source_record_id: str) -> list[RawRecord]:
        stmt = (
            select(raw_record)
            .where(
                and_(
                    raw_record.c.source_type == source_type,
                    raw_record.c.source_record_id == source_record_id,
                )
            )
            .order_by(raw_record.c.version.desc(), raw_record.c.available_at.desc())
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_model(r) for r in rows]

    def list_quarantined(self, limit: int = 100) -> list[RawRecord]:
        stmt = (
            select(raw_record)
            .where(raw_record.c.status == "QUARANTINED")
            .order_by(raw_record.c.ingested_tick.desc(), raw_record.c.raw_id)
            .limit(limit)
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_model(r) for r in rows]

    def _row_to_model(self, r: Any) -> RawRecord:
        return RawRecord(
            raw_id=r["raw_id"],
            source_type=SourceType(r["source_type"]),
            source_system=r["source_system"],
            source_record_id=r["source_record_id"],
            version=r["version"],
            payload=json.loads(r["payload_json"]),
            event_time=ensure_utc(r["event_time"]),
            available_at=ensure_utc(r["available_at"]),
            ingested_tick=ensure_utc(r["ingested_tick"]),
            checksum=r["checksum"],
            status=r["status"],
            quarantine_reasons=json.loads(r["quarantine_reasons_json"]),
        )


class SignalRepo:
    """Stores canonical Signal records."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._sig_cache: dict[tuple[str, int, str], Signal] = {}
        self._by_id: dict[str, Signal] = {}

    def clear_cache(self) -> None:
        self._sig_cache.clear()
        self._by_id.clear()

    def upsert(self, sig: Signal, *, raw_id: str | None = None) -> None:
        self._sig_cache[(sig.signal_id, sig.version, raw_id or "")] = sig
        self._by_id[sig.signal_id] = sig
        row = {
            "signal_id": sig.signal_id,
            "source_type": str(sig.source_type),
            "source_record_id": sig.source_record_id,
            "version": sig.version,
            "raw_id": raw_id,
            "title": sig.title,
            "description": sig.description,
            "category": sig.category,
            "severity_raw": sig.severity_raw,
            "severity": sig.severity,
            "status": sig.status,
            "event_time": serialize_utc(sig.event_time),
            "event_end": serialize_utc(sig.event_end) if sig.event_end else None,
            "available_at": serialize_utc(sig.available_at),
            "entity_refs_json": _json_dump(sig.entity_refs),
            "metrics_json": _json_dump(sig.metrics),
            "flags_json": _json_dump(sig.flags),
            "retracted": sig.retracted,
            "is_current": True,
            "superseded_by": None,
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(
                select(signal.c.signal_id).where(signal.c.signal_id == sig.signal_id)
            ).first()
            if existing is None:
                conn.execute(signal.insert(), row)
            else:
                conn.execute(
                    signal.update().where(signal.c.signal_id == sig.signal_id).values(**row)
                )

    def get(self, signal_id: str) -> Signal | None:
        cached = self._by_id.get(signal_id)
        if cached is not None:
            return cached
        with get_connection(self.engine) as conn:
            row = conn.execute(select(signal).where(signal.c.signal_id == signal_id)).mappings().first()
        return self._row_to_model(row) if row is not None else None

    def get_many(self, signal_ids: Iterable[str]) -> dict[str, Signal]:
        ids = list(signal_ids)
        if not ids:
            return {}
        out: dict[str, Signal] = {}
        missing: list[str] = []
        for sid in ids:
            c = self._by_id.get(sid)
            if c is not None:
                out[sid] = c
            else:
                missing.append(sid)
        if missing:
            with get_connection(self.engine) as conn:
                rows = conn.execute(select(signal).where(signal.c.signal_id.in_(missing))).mappings().all()
            for r in rows:
                sig = self._row_to_model(r)
                out[sig.signal_id] = sig
        return out

    def list_window(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        available_until: datetime | None = None,
        source_type: SourceType | str | None = None,
        entity_id: str | None = None,
        q: str | None = None,
        flag: str | None = None,
        limit: int | None = None,
    ) -> list[Signal]:
        """Signals in the window, oldest first. A ``limit`` keeps the newest matches, never the oldest."""
        stmt = select(signal)
        if start is not None:
            stmt = stmt.where(signal.c.event_time >= serialize_utc(start))
        if end is not None:
            stmt = stmt.where(signal.c.event_time <= serialize_utc(end))
        if available_until is not None:
            stmt = stmt.where(signal.c.available_at <= serialize_utc(available_until))
        if source_type is not None:
            stmt = stmt.where(signal.c.source_type == str(source_type))
        stmt = stmt.order_by(signal.c.event_time.desc(), signal.c.signal_id.desc())
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()

        results: list[Signal] = []
        q_low = q.lower().strip() if q else None
        for r in rows:
            sig = self._row_to_model(r)
            if entity_id is not None:
                all_refs = {eid for lst in sig.entity_refs.values() for eid in lst}
                if entity_id not in all_refs:
                    continue
            if flag is not None and flag not in sig.flags:
                continue
            if q_low and q_low not in sig.title.lower() and q_low not in sig.description.lower():
                continue
            results.append(sig)
            if limit is not None and len(results) >= limit:
                break
        results.reverse()
        return results

    def count(self) -> int:
        with get_connection(self.engine) as conn:
            val = conn.execute(select(func.count()).select_from(signal)).scalar_one()
        return int(val)

    def recent_complaints_same_channel(self, channel: str, since: datetime, until: datetime) -> list[Signal]:
        stmt = select(signal).where(
            and_(
                signal.c.source_type == str(SourceType.COMPLAINT),
                signal.c.event_time >= serialize_utc(since),
                signal.c.event_time <= serialize_utc(until),
            )
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        out: list[Signal] = []
        for r in rows:
            sig = self._row_to_model(r)
            if sig.category == channel or sig.metrics.get("channel_hash") == hash(channel) % 10000:
                out.append(sig)
            elif channel and f"channel:{channel}" in sig.flags:
                out.append(sig)
        return out

    def _row_to_model(self, r: Any) -> Signal:
        ckey = (r["signal_id"], int(r["version"]), str(r["raw_id"] or ""))
        cached = self._sig_cache.get(ckey)
        if cached is not None:
            return cached
        sig = Signal.model_construct(
            signal_id=r["signal_id"],
            source_type=SourceType(r["source_type"]),
            source_record_id=r["source_record_id"],
            version=r["version"],
            title=r["title"],
            description=r["description"],
            category=r["category"],
            severity_raw=r["severity_raw"],
            severity=float(r["severity"]),
            status=r["status"],
            event_time=datetime.fromisoformat(r["event_time"]),
            event_end=datetime.fromisoformat(r["event_end"]) if r["event_end"] else None,
            available_at=datetime.fromisoformat(r["available_at"]),
            entity_refs=json.loads(r["entity_refs_json"]),
            metrics=json.loads(r["metrics_json"]),
            flags=json.loads(r["flags_json"]),
            retracted=bool(r["retracted"]),
        )
        if len(self._sig_cache) < 20000:
            self._sig_cache[ckey] = sig
        self._by_id[sig.signal_id] = sig
        return sig


class TimeseriesRepo:
    """Stores and queries bulk hourly telemetry points."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._raw_cache: dict[tuple[str, str], list[tuple[datetime, float | None, datetime]]] = {}
        self._ts_index: dict[tuple[str, str], list[datetime]] = {}

    def clear_cache(self) -> None:
        self._raw_cache.clear()
        self._ts_index.clear()

    def bulk_upsert(self, points: list[dict[str, Any]]) -> None:
        if not points:
            return
        sql_text = (
            "INSERT OR REPLACE INTO timeseries_point (metric_id, entity_id, ts, value, unit, available_at) "
            "VALUES (:metric_id, :entity_id, :ts, :value, :unit, :available_at)"
        )
        from sqlalchemy import text

        with get_connection(self.engine, write=True) as conn:
            conn.execute(text(sql_text), points)

        by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for p in points:
            by_key.setdefault((p["metric_id"], p["entity_id"]), []).append(p)
        for key, pts_list in by_key.items():
            cached = self._raw_cache.get(key)
            if cached is None:
                continue
            ts_idx = self._ts_index[key]
            # Fast append when all new points are strictly after cached tail
            try:
                last_ts = ts_idx[-1] if ts_idx else None
                parsed = [
                    (
                        datetime.fromisoformat(p["ts"]),
                        None if p["value"] is None else float(p["value"]),
                        datetime.fromisoformat(p["available_at"]),
                    )
                    for p in pts_list
                ]
                parsed.sort(key=lambda item: item[0])
                if parsed and (last_ts is None or parsed[0][0] > last_ts) and all(
                    parsed[i][0] < parsed[i + 1][0] for i in range(len(parsed) - 1)
                ):
                    cached.extend(parsed)
                    ts_idx.extend(x[0] for x in parsed)
                else:
                    self._raw_cache.pop(key, None)
                    self._ts_index.pop(key, None)
            except Exception:  # noqa: BLE001
                self._raw_cache.pop(key, None)
                self._ts_index.pop(key, None)

    def fetch_raw_pairs(
        self,
        metric_id: str,
        entity_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        available_until: datetime | None = None,
    ) -> list[tuple[datetime, float | None]]:
        """Fast tuple query with monotonic in-memory caching to avoid repeated SQLite ISO parsing."""
        key = (metric_id, entity_id)
        cached = self._raw_cache.get(key)
        if cached is None:
            stmt = (
                select(
                    timeseries_point.c.ts,
                    timeseries_point.c.value,
                    timeseries_point.c.available_at,
                )
                .where(
                    and_(
                        timeseries_point.c.metric_id == metric_id,
                        timeseries_point.c.entity_id == entity_id,
                    )
                )
                .order_by(timeseries_point.c.ts)
            )
            with get_connection(self.engine) as conn:
                rows = conn.execute(stmt).all()
            cached = [
                (datetime.fromisoformat(r[0]), r[1], datetime.fromisoformat(r[2]))
                for r in rows
            ]
            self._raw_cache[key] = cached
            self._ts_index[key] = [p[0] for p in cached]

        ts_idx = self._ts_index[key]
        lo = bisect.bisect_left(ts_idx, start) if start is not None else 0
        hi = bisect.bisect_right(ts_idx, end) if end is not None else len(cached)
        if available_until is None:
            return [(cached[i][0], cached[i][1]) for i in range(lo, hi)]
        return [(cached[i][0], cached[i][1]) for i in range(lo, hi) if cached[i][2] <= available_until]

    def fetch_series(
        self,
        metric_id: str,
        entity_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        available_until: datetime | None = None,
    ) -> list[TimeseriesPoint]:
        stmt = select(timeseries_point).where(
            and_(
                timeseries_point.c.metric_id == metric_id,
                timeseries_point.c.entity_id == entity_id,
            )
        )
        if start is not None:
            stmt = stmt.where(timeseries_point.c.ts >= serialize_utc(start))
        if end is not None:
            stmt = stmt.where(timeseries_point.c.ts <= serialize_utc(end))
        if available_until is not None:
            stmt = stmt.where(timeseries_point.c.available_at <= serialize_utc(available_until))
        stmt = stmt.order_by(timeseries_point.c.ts)
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [
            TimeseriesPoint(
                metric_id=r["metric_id"],
                entity_id=r["entity_id"],
                ts=ensure_utc(r["ts"]),
                value=r["value"],
                unit=r["unit"],
                available_at=ensure_utc(r["available_at"]),
            )
            for r in rows
        ]

    def list_series_keys(self, available_until: datetime | None = None) -> list[tuple[str, str]]:
        stmt = select(timeseries_point.c.metric_id, timeseries_point.c.entity_id).distinct()
        if available_until is not None:
            stmt = stmt.where(timeseries_point.c.available_at <= serialize_utc(available_until))
        stmt = stmt.order_by(timeseries_point.c.entity_id, timeseries_point.c.metric_id)
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).all()
        return [(r[0], r[1]) for r in rows]

    def count(self) -> int:
        with get_connection(self.engine) as conn:
            val = conn.execute(select(func.count()).select_from(timeseries_point)).scalar_one()
        return int(val)


class EpisodeRepo:
    """Persists AnomalyEpisode and BurstEpisode metadata."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def upsert(self, ep: EpisodeSummary) -> None:
        row = {
            "episode_id": ep.episode_id,
            "kind": ep.kind,
            "metric_or_key": ep.metric_or_key,
            "entity_id": ep.entity_id,
            "start": serialize_utc(ep.start),
            "end": serialize_utc(ep.end) if ep.end else None,
            "peak_z": float(ep.peak_z),
            "direction": ep.direction,
            "recurrence": int(ep.recurrence),
            "status": ep.status,
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(
                select(episode.c.episode_id).where(episode.c.episode_id == ep.episode_id)
            ).first()
            if existing is None:
                conn.execute(episode.insert(), row)
            else:
                conn.execute(episode.update().where(episode.c.episode_id == ep.episode_id).values(**row))

    def list_for_series(self, kind: str, metric_or_key: str, entity_id: str) -> list[EpisodeSummary]:
        stmt = (
            select(episode)
            .where(
                and_(
                    episode.c.kind == kind,
                    episode.c.metric_or_key == metric_or_key,
                    episode.c.entity_id == entity_id,
                )
            )
            .order_by(episode.c.start)
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_model(r) for r in rows]

    def list_all(self, *, entity_id: str | None = None) -> list[EpisodeSummary]:
        stmt = select(episode).order_by(episode.c.start)
        if entity_id is not None:
            stmt = stmt.where(episode.c.entity_id == entity_id)
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_model(r) for r in rows]

    def _row_to_model(self, r: Any) -> EpisodeSummary:
        return EpisodeSummary(
            episode_id=r["episode_id"],
            kind=r["kind"],
            metric_or_key=r["metric_or_key"],
            entity_id=r["entity_id"],
            start=ensure_utc(r["start"]),
            end=ensure_utc(r["end"]) if r["end"] else None,
            peak_z=float(r["peak_z"]),
            direction=r["direction"],
            recurrence=int(r["recurrence"]),
            status=r["status"],
        )


class SimStateRepo:
    """Persists single-row simulation clock state."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save(
        self,
        *,
        start: datetime,
        end: datetime,
        step: str,
        now: datetime,
        dataset: str,
        seed: int,
        status: str,
    ) -> None:
        row = {
            "id": 1,
            "start": serialize_utc(start),
            "end": serialize_utc(end),
            "step": step,
            "now": serialize_utc(now),
            "dataset": dataset,
            "seed": seed,
            "status": status,
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(select(sim_state.c.id).where(sim_state.c.id == 1)).first()
            if existing is None:
                conn.execute(sim_state.insert(), row)
            else:
                conn.execute(sim_state.update().where(sim_state.c.id == 1).values(**row))

    def load(self) -> dict[str, Any] | None:
        with get_connection(self.engine) as conn:
            row = conn.execute(select(sim_state).where(sim_state.c.id == 1)).mappings().first()
        return dict(row) if row is not None else None


@dataclass
class HypothesisRecord:
    hypothesis_id: str
    failure_mode_id: str
    scope_key: str
    scope_entities: list[str]
    created_tick: datetime
    evolved_from: str | None = None
    muted_until: dict[str, Any] | None = None


class HypothesisRepo:
    """Stores hypotheses and daily score snapshots."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def upsert_hypothesis(self, rec: HypothesisRecord) -> None:
        row = {
            "hypothesis_id": rec.hypothesis_id,
            "failure_mode_id": rec.failure_mode_id,
            "scope_key": rec.scope_key,
            "scope_entities_json": _json_dump(rec.scope_entities),
            "created_tick": serialize_utc(rec.created_tick),
            "evolved_from": rec.evolved_from,
            "muted_until_json": _json_dump(rec.muted_until) if rec.muted_until else None,
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(
                select(hypothesis.c.hypothesis_id).where(hypothesis.c.hypothesis_id == rec.hypothesis_id)
            ).first()
            if existing is None:
                conn.execute(hypothesis.insert(), row)
            else:
                conn.execute(
                    hypothesis.update().where(hypothesis.c.hypothesis_id == rec.hypothesis_id).values(**row)
                )

    def get_hypothesis(self, hypothesis_id: str) -> HypothesisRecord | None:
        with get_connection(self.engine) as conn:
            row = conn.execute(
                select(hypothesis).where(hypothesis.c.hypothesis_id == hypothesis_id)
            ).mappings().first()
        return self._row_to_hyp(row) if row else None

    def list_hypotheses(self) -> list[HypothesisRecord]:
        with get_connection(self.engine) as conn:
            rows = conn.execute(select(hypothesis).order_by(hypothesis.c.hypothesis_id)).mappings().all()
        return [self._row_to_hyp(r) for r in rows]

    def set_mute(self, hypothesis_id: str, muted_info: dict[str, Any] | None) -> None:
        with get_connection(self.engine, write=True) as conn:
            conn.execute(
                hypothesis.update()
                .where(hypothesis.c.hypothesis_id == hypothesis_id)
                .values(muted_until_json=_json_dump(muted_info) if muted_info is not None else None)
            )

    def save_snapshot(self, snap: HypothesisSnapshot) -> None:
        tick_str = serialize_utc(snap.tick)
        row = {
            "hypothesis_id": snap.hypothesis_id,
            "tick": tick_str,
            "features_json": _json_dump(snap.features),
            "contributions_json": _json_dump([c.model_dump(mode="json") for c in snap.contributions]),
            "gates_json": _json_dump({"gates": snap.gates, "reasons": snap.gate_reasons}),
            "p_mid": float(snap.p_mid),
            "p_opt": float(snap.p_opt),
            "p_pess": float(snap.p_pess),
            "ci_low": float(snap.ci_low),
            "ci_high": float(snap.ci_high),
            "state": str(snap.state),
            "evidence_ids_json": _json_dump(snap.evidence_ids),
            "uncertainty_json": _json_dump({
                "reasons": [r.model_dump(mode="json") for r in snap.uncertainty_reasons],
                "open_questions": snap.open_questions,
            }),
            "recomputed_due_to_late_json": _json_dump(snap.recomputed_due_to_late),
            "config_hash": snap.config_hash,
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(
                select(score_snapshot.c.hypothesis_id).where(
                    and_(score_snapshot.c.hypothesis_id == snap.hypothesis_id, score_snapshot.c.tick == tick_str)
                )
            ).first()
            if existing is None:
                conn.execute(score_snapshot.insert(), row)
            else:
                conn.execute(
                    score_snapshot.update()
                    .where(
                        and_(score_snapshot.c.hypothesis_id == snap.hypothesis_id, score_snapshot.c.tick == tick_str)
                    )
                    .values(**row)
                )

    def history(self, hypothesis_id: str) -> list[HypothesisSnapshot]:
        hyp = self.get_hypothesis(hypothesis_id)
        if hyp is None:
            return []
        stmt = (
            select(score_snapshot)
            .where(score_snapshot.c.hypothesis_id == hypothesis_id)
            .order_by(score_snapshot.c.tick)
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_snap(r, hyp) for r in rows]

    def latest_snapshots(self) -> list[HypothesisSnapshot]:
        hyps = {h.hypothesis_id: h for h in self.list_hypotheses()}
        if not hyps:
            return []
        with get_connection(self.engine) as conn:
            rows = conn.execute(
                select(score_snapshot).order_by(score_snapshot.c.hypothesis_id, desc(score_snapshot.c.tick))
            ).mappings().all()
        seen: set[str] = set()
        out: list[HypothesisSnapshot] = []
        for r in rows:
            hid = r["hypothesis_id"]
            if hid in seen or hid not in hyps:
                continue
            seen.add(hid)
            out.append(self._row_to_snap(r, hyps[hid]))
        return out

    def _row_to_hyp(self, r: Any) -> HypothesisRecord:
        return HypothesisRecord(
            hypothesis_id=r["hypothesis_id"],
            failure_mode_id=r["failure_mode_id"],
            scope_key=r["scope_key"],
            scope_entities=json.loads(r["scope_entities_json"]),
            created_tick=ensure_utc(r["created_tick"]),
            evolved_from=r["evolved_from"],
            muted_until=json.loads(r["muted_until_json"]) if r["muted_until_json"] else None,
        )

    def _row_to_snap(self, r: Any, hyp: HypothesisRecord) -> HypothesisSnapshot:
        gates_blob = json.loads(r["gates_json"])
        unc_blob = json.loads(r["uncertainty_json"])
        return HypothesisSnapshot(
            hypothesis_id=r["hypothesis_id"],
            failure_mode_id=hyp.failure_mode_id,
            scope_key=hyp.scope_key,
            scope_entities=hyp.scope_entities,
            tick=ensure_utc(r["tick"]),
            features=json.loads(r["features_json"]),
            contributions=[FeatureContribution.model_validate(c) for c in json.loads(r["contributions_json"])],
            gates=gates_blob.get("gates", {}),
            gate_reasons=gates_blob.get("reasons", []),
            p_mid=float(r["p_mid"]),
            p_opt=float(r["p_opt"]),
            p_pess=float(r["p_pess"]),
            ci_low=float(r["ci_low"]),
            ci_high=float(r["ci_high"]),
            state=HypothesisState(r["state"]),
            evidence_ids=json.loads(r["evidence_ids_json"]),
            uncertainty_reasons=[UncertaintyReason.model_validate(u) for u in unc_blob.get("reasons", [])],
            open_questions=unc_blob.get("open_questions", []),
            recomputed_due_to_late=json.loads(r["recomputed_due_to_late_json"]),
            config_hash=r["config_hash"],
        )


class InsightRepo:
    """Stores versioned Insight objects and their current review state."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save_version(self, ins: Insight, *, tick: datetime) -> None:
        head_row = {
            "insight_id": ins.insight_id,
            "hypothesis_id": ins.hypothesis_id,
            "kind": str(ins.kind),
            "current_version": ins.version,
            "state": str(ins.state),
            "review_status": str(ins.review_status),
            "first_signal_at": serialize_utc(ins.timing.first_signal_at),
            "watch_since": serialize_utc(ins.timing.watch_since) if ins.timing.watch_since else None,
            "became_significant_at": (
                serialize_utc(ins.timing.became_significant_at) if ins.timing.became_significant_at else None
            ),
            "assignee": None,
            "updated_tick": serialize_utc(tick),
        }
        ver_row = {
            "insight_id": ins.insight_id,
            "version": ins.version,
            "payload_json": ins.model_dump_json(by_alias=True),
            "narrative_text": ins.narrative.text,
            "narrative_source": ins.narrative.source,
            "created_tick": serialize_utc(tick),
        }
        with get_connection(self.engine, write=True) as conn:
            existing = conn.execute(
                select(insight.c.insight_id, insight.c.assignee).where(insight.c.insight_id == ins.insight_id)
            ).mappings().first()
            if existing is None:
                conn.execute(insight.insert(), head_row)
            else:
                head_row["assignee"] = existing["assignee"]
                conn.execute(insight.update().where(insight.c.insight_id == ins.insight_id).values(**head_row))
            ver_exists = conn.execute(
                select(insight_version.c.insight_id).where(
                    and_(insight_version.c.insight_id == ins.insight_id, insight_version.c.version == ins.version)
                )
            ).first()
            if ver_exists is None:
                conn.execute(insight_version.insert(), ver_row)
            else:
                conn.execute(
                    insight_version.update()
                    .where(
                        and_(insight_version.c.insight_id == ins.insight_id, insight_version.c.version == ins.version)
                    )
                    .values(**ver_row)
                )

    def get(self, insight_id: str, *, version: int | None = None, as_of: datetime | None = None) -> Insight | None:
        with get_connection(self.engine) as conn:
            if version is not None:
                vrow = conn.execute(
                    select(insight_version).where(
                        and_(insight_version.c.insight_id == insight_id, insight_version.c.version == version)
                    )
                ).mappings().first()
                return Insight.model_validate_json(vrow["payload_json"]) if vrow else None
            if as_of is not None:
                vrow = conn.execute(
                    select(insight_version)
                    .where(
                        and_(
                            insight_version.c.insight_id == insight_id,
                            insight_version.c.created_tick <= serialize_utc(as_of),
                        )
                    )
                    .order_by(desc(insight_version.c.version))
                ).mappings().first()
                return Insight.model_validate_json(vrow["payload_json"]) if vrow else None
            head = conn.execute(select(insight).where(insight.c.insight_id == insight_id)).mappings().first()
            if head is None:
                return None
            vrow = conn.execute(
                select(insight_version).where(
                    and_(
                        insight_version.c.insight_id == insight_id,
                        insight_version.c.version == head["current_version"],
                    )
                )
            ).mappings().first()
            return Insight.model_validate_json(vrow["payload_json"]) if vrow else None

    def get_by_hypothesis(self, hypothesis_id: str) -> Insight | None:
        with get_connection(self.engine) as conn:
            head = conn.execute(
                select(insight).where(insight.c.hypothesis_id == hypothesis_id)
            ).mappings().first()
        if head is None:
            return None
        return self.get(head["insight_id"])

    def list_all(
        self,
        *,
        state: HypothesisState | str | None = None,
        review_status: ReviewStatus | str | None = None,
        kind: InsightKind | str | None = None,
    ) -> list[Insight]:
        stmt = select(insight).order_by(insight.c.updated_tick.desc(), insight.c.insight_id)
        if state is not None:
            stmt = stmt.where(insight.c.state == str(state))
        if review_status is not None:
            stmt = stmt.where(insight.c.review_status == str(review_status))
        if kind is not None:
            stmt = stmt.where(insight.c.kind == str(kind))
        with get_connection(self.engine) as conn:
            heads = conn.execute(stmt).mappings().all()
        out: list[Insight] = []
        for h in heads:
            ins = self.get(h["insight_id"], version=h["current_version"])
            if ins is not None:
                out.append(ins)
        return out

    def list_versions(self, insight_id: str) -> list[Insight]:
        stmt = (
            select(insight_version)
            .where(insight_version.c.insight_id == insight_id)
            .order_by(insight_version.c.version)
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [Insight.model_validate_json(r["payload_json"]) for r in rows]

    def update_head_review(self, insight_id: str, review_status: ReviewStatus, assignee: str | None = None) -> None:
        vals: dict[str, Any] = {"review_status": str(review_status)}
        if assignee is not None:
            vals["assignee"] = assignee
        with get_connection(self.engine, write=True) as conn:
            conn.execute(insight.update().where(insight.c.insight_id == insight_id).values(**vals))


class ReviewRepo:
    """Stores reviewer workflow actions."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def insert(self, act: ReviewAction) -> None:
        row = {
            "action_id": act.action_id,
            "insight_id": act.insight_id,
            "insight_version": act.insight_version,
            "actor": act.actor,
            "role": str(act.role),
            "action": str(act.action),
            "reason_code": act.reason_code,
            "reason_text": act.reason_text,
            "payload_json": _json_dump(act.payload),
            "wall_time": serialize_utc(act.wall_time),
            "sim_time": serialize_utc(act.sim_time),
        }
        with get_connection(self.engine, write=True) as conn:
            conn.execute(review_action.insert(), row)

    def list_for_insight(self, insight_id: str) -> list[ReviewAction]:
        stmt = (
            select(review_action)
            .where(review_action.c.insight_id == insight_id)
            .order_by(review_action.c.wall_time, review_action.c.action_id)
        )
        with get_connection(self.engine) as conn:
            rows = conn.execute(stmt).mappings().all()
        return [
            ReviewAction(
                action_id=r["action_id"],
                insight_id=r["insight_id"],
                insight_version=r["insight_version"],
                actor=r["actor"],
                role=ActorRole(r["role"]),
                action=ReviewActionType(r["action"]),
                reason_code=r["reason_code"],
                reason_text=r["reason_text"],
                payload=json.loads(r["payload_json"]),
                wall_time=ensure_utc(r["wall_time"]),
                sim_time=ensure_utc(r["sim_time"]),
            )
            for r in rows
        ]


class LLMCallRepo:
    """Persists AI call audit records (PLAN.md §16.6)."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def insert(self, row: dict[str, Any]) -> None:
        with get_connection(self.engine, write=True) as conn:
            conn.execute(llm_call.insert(), row)

    def list_for_insight(self, insight_id: str) -> list[dict[str, Any]]:
        with get_connection(self.engine) as conn:
            rows = conn.execute(
                select(llm_call).where(llm_call.c.insight_id == insight_id).order_by(llm_call.c.wall_time.desc())
            ).mappings().all()
        return [dict(r) for r in rows]

    def counts(self) -> tuple[int, int]:
        with get_connection(self.engine) as conn:
            ok_cnt = conn.execute(select(func.count()).select_from(llm_call).where(llm_call.c.validated.is_(True))).scalar_one()
            fail_cnt = conn.execute(select(func.count()).select_from(llm_call).where(llm_call.c.validated.is_(False))).scalar_one()
        return int(ok_cnt), int(fail_cnt)


class EvalRepo:
    """Stores evaluation run reports."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save(self, row: dict[str, Any]) -> None:
        with get_connection(self.engine, write=True) as conn:
            conn.execute(eval_run.insert(), row)

    def latest(self) -> dict[str, Any] | None:
        with get_connection(self.engine) as conn:
            row = conn.execute(select(eval_run).order_by(eval_run.c.finished.desc())).mappings().first()
        return dict(row) if row else None
