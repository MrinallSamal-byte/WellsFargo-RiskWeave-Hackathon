"""Ingestion service implementing discrete and vectorised telemetry paths (PLAN.md §10.2)."""

from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from riskweave.db.repositories import RawRepo, ReferenceRepo, SignalRepo, TimeseriesRepo
from riskweave.ingest.dedupe import (
    compute_checksum,
    is_near_duplicate_complaint,
    is_retracted,
    make_raw_id,
    make_signal_id,
    resolve_version_action,
)
from riskweave.ingest.mapper import load_severity_maps, load_source_mappings, map_raw_record
from riskweave.ingest.pii import mask_payload
from riskweave.ingest.validator import validate_mapped_record
from riskweave.models.common import EntityType, SourceType, ensure_utc, serialize_utc
from riskweave.models.ingest import IngestResult, QuarantineItem
from riskweave.models.records import RawRecord, Signal

logger = logging.getLogger(__name__)


class IngestRepos:
    """Lightweight repo bundle matching AGENTS.md §5 IngestService(repos, audit, rules)."""

    def __init__(
        self,
        *,
        raw: RawRepo,
        signal: SignalRepo,
        timeseries: TimeseriesRepo,
        reference: ReferenceRepo,
    ) -> None:
        self.raw = raw
        self.signal = signal
        self.timeseries = timeseries
        self.reference = reference


class IngestService:
    """Bitemporal mapping, validation, PII masking, dedupe, and persistence (PLAN.md §10.2)."""

    def __init__(
        self,
        repos: IngestRepos,
        audit: Any,
        rules: dict[str, Any],
        *,
        config_dir: str | Path = "code/config",
        mappings: dict[str, Any] | None = None,
        severity_maps: dict[str, Any] | None = None,
        sim_end: datetime | None = None,
    ) -> None:
        self.repos = repos
        self.audit = audit
        self.rules = rules
        self.mappings = mappings if mappings is not None else load_source_mappings(config_dir)
        self.severity_maps = severity_maps if severity_maps is not None else load_severity_maps(config_dir)
        self.sim_end = sim_end or ensure_utc("2026-11-29T23:59:59Z")
        self._metric_specs_cache: dict[tuple[str, str], dict[str, Any]] | None = None
        self._known_entities_cache: set[str] | None = None
        self._entity_alias_cache: dict[str, str] | None = None

    def _get_known_entities(self) -> set[str]:
        if self._known_entities_cache is None:
            self._known_entities_cache = self.repos.reference.all_ids()
        return self._known_entities_cache

    def _get_entity_aliases(self) -> dict[str, str]:
        if self._entity_alias_cache is None:
            aliases: dict[str, str] = {}
            for ent in self.repos.reference.list_all():
                aliases[ent.entity_id.strip().lower()] = ent.entity_id
                if ent.name and ent.name.strip():
                    aliases.setdefault(ent.name.strip().lower(), ent.entity_id)
            self._entity_alias_cache = aliases
        return self._entity_alias_cache

    def _get_metric_specs(self) -> dict[tuple[str, str], dict[str, Any]]:
        if self._metric_specs_cache is None:
            specs: dict[tuple[str, str], dict[str, Any]] = {}
            for app in self.repos.reference.list_all(EntityType.APPLICATION):
                for m in app.attributes.get("metrics", []):
                    specs[(app.entity_id, m["metric_id"])] = m
            self._metric_specs_cache = specs
        return self._metric_specs_cache

    def refresh_reference_cache(self) -> None:
        self._metric_specs_cache = None
        self._known_entities_cache = None
        self._entity_alias_cache = None

    def ingest(
        self,
        records: Iterable[dict[str, Any]],
        source_type: SourceType,
        *,
        sim_now: datetime,
        from_api: bool = False,
    ) -> IngestResult:
        """Ingest a batch of records for one SourceType at tick sim_now."""
        utc_now = ensure_utc(sim_now)
        rows = list(records)
        if not rows:
            return IngestResult()

        if source_type == SourceType.TELEMETRY:
            return self._ingest_telemetry_fast(rows, sim_now=utc_now, from_api=from_api)

        result = IngestResult()
        known_ids = self._get_known_entities()
        accepted_signals_batch: list[Signal] = []

        for row in rows:
            try:
                self._ingest_row(row, source_type, utc_now, from_api, known_ids, accepted_signals_batch, result)
            except Exception as exc:  # noqa: BLE001 - one unreadable record must not stop the batch or the replay
                logger.warning("Record could not be processed: %s", type(exc).__name__)
                self._set_aside_unreadable(row, source_type, utc_now, exc, result)

        return result

    def _ingest_row(
        self,
        row: dict[str, Any],
        source_type: SourceType,
        utc_now: datetime,
        from_api: bool,
        known_ids: set[str],
        accepted_signals_batch: list[Signal],
        result: IngestResult,
    ) -> None:
        """Validate, version and store one non-telemetry record, or set it aside with reasons (PLAN.md §10.2)."""
        # csv.DictReader files cells beyond the header under the key None. Blank ones are harmless; others mean the
        # row is badly quoted and its fields have probably slid into the wrong columns.
        overflow = [str(v).strip() for v in (row.get(None) or [])]
        row = {k: v for k, v in row.items() if k is not None}
        mapped = map_raw_record(row, source_type, self.mappings)
        masked_payload, masked_fields = mask_payload(mapped["payload"])
        if masked_fields:
            mapped["payload"] = masked_payload
            # Re-map after masking so Signal carries scrubbed text too
            mapped = map_raw_record(masked_payload, source_type, self.mappings)

        checksum = compute_checksum(mapped["payload"])
        val_res = validate_mapped_record(
            mapped,
            source_type,
            sim_now=utc_now,
            sim_end=self.sim_end,
            known_entity_ids=known_ids,
            severity_maps=self.severity_maps,
            from_api=from_api,
            entity_aliases=self._get_entity_aliases(),
        )
        if any(overflow):
            val_res.quarantine_reasons.append("MALFORMED_ROW_EXTRA_CELLS")
            val_res.ok = False
        flags = list(val_res.flags)
        if masked_fields:
            flags.append("PII_MASKED")
            self.audit.append(
                "PII_MASKED",
                object_type="raw_record",
                object_id=mapped["source_record_id"] or "UNKNOWN",
                payload={"source_type": str(source_type), "fields": masked_fields},
                sim_time=utc_now,
            )

        if not val_res.ok:
            rec_id = mapped["source_record_id"] or f"MISSING-{len(result.quarantined)}"
            raw_id = make_raw_id(source_type, rec_id, mapped["version"], checksum)
            raw_rec = RawRecord(
                raw_id=raw_id,
                source_type=source_type,
                source_system=mapped["source_system"],
                source_record_id=rec_id,
                version=mapped["version"],
                payload=mapped["payload"],
                event_time=val_res.event_time or utc_now,
                available_at=val_res.available_at or utc_now,
                ingested_tick=utc_now,
                checksum=checksum,
                status="QUARANTINED",
                quarantine_reasons=val_res.quarantine_reasons,
            )
            self.repos.raw.insert(raw_rec, flags=flags)
            result.quarantined.append(
                QuarantineItem(
                    source_record_id=mapped["source_record_id"] or None,
                    source_type=source_type,
                    raw_id=raw_id,
                    reasons=val_res.quarantine_reasons,
                )
            )
            self.audit.append(
                "RECORD_QUARANTINED",
                object_type="raw_record",
                object_id=raw_id,
                payload={"source_record_id": rec_id, "reasons": val_res.quarantine_reasons},
                sim_time=utc_now,
            )
            return

        assert val_res.event_time is not None and val_res.available_at is not None
        rec_id = mapped["source_record_id"]
        existing_raws = [r for r in self.repos.raw.find_by_key(str(source_type), rec_id) if r.status != "QUARANTINED"]
        action = resolve_version_action(
            existing_raws=existing_raws,
            new_version=mapped["version"],
            new_checksum=checksum,
            new_available_at=val_res.available_at,
        )

        if action == "DUPLICATE":
            result.duplicates += 1
            self.audit.append(
                "RECORD_DUPLICATE_IGNORED",
                object_type="raw_record",
                object_id=rec_id,
                payload={"source_type": str(source_type), "version": mapped["version"]},
                sim_time=utc_now,
            )
            return

        raw_id = make_raw_id(source_type, rec_id, mapped["version"], checksum)
        raw_status = "SUPERSEDED" if action == "HISTORICAL" else "ACCEPTED"
        raw_rec = RawRecord(
            raw_id=raw_id,
            source_type=source_type,
            source_system=mapped["source_system"],
            source_record_id=rec_id,
            version=mapped["version"],
            payload=mapped["payload"],
            event_time=val_res.event_time,
            available_at=val_res.available_at,
            ingested_tick=utc_now,
            checksum=checksum,
            status=raw_status,
            quarantine_reasons=[],
        )
        self.repos.raw.insert(raw_rec, flags=flags)

        if action == "HISTORICAL":
            self.audit.append(
                "RECORD_VERSIONED",
                object_type="raw_record",
                object_id=raw_id,
                payload={"source_record_id": rec_id, "historical_out_of_order": True},
                sim_time=utc_now,
            )
            return

        if action == "SUPERSEDE":
            self.repos.raw.mark_superseded(str(source_type), rec_id, exclude_raw_id=raw_id)

        retracted = is_retracted(mapped["status"], mapped["resolution_code"], self.severity_maps)
        if source_type == SourceType.COMPLAINT and not retracted:
            if is_near_duplicate_complaint(
                text=mapped["description"],
                channel=mapped["channel"],
                event_time=val_res.event_time,
                signal_repo=self.repos.signal,
                recent_batch=accepted_signals_batch,
            ):
                retracted = True
                flags.append("NEAR_DUPLICATE_COMPLAINT")

        # Also track source_system inside metrics or flags? Keep metrics numeric only; store source_system in payload/flags
        sig_id = make_signal_id(source_type, rec_id)
        if f"src_sys:{mapped['source_system']}" not in flags:
            flags.append(f"src_sys:{mapped['source_system']}")

        sig = Signal(
            signal_id=sig_id,
            source_type=source_type,
            source_record_id=rec_id,
            version=mapped["version"],
            title=mapped["title"],
            description=mapped["description"],
            category=mapped["category"],
            severity_raw=mapped["severity_raw"],
            severity=val_res.severity,
            status=mapped["status"],
            event_time=val_res.event_time,
            event_end=val_res.event_end,
            available_at=val_res.available_at,
            entity_refs=val_res.entity_refs,
            metrics=val_res.metrics,
            flags=flags,
            retracted=retracted,
        )
        self.repos.signal.upsert(sig, raw_id=raw_id)
        accepted_signals_batch.append(sig)
        result.accepted_ids.append(sig_id)
        result.changed_ids.append(sig_id)
        if "LATE_ARRIVAL" in flags:
            result.late_ids.append(sig_id)

        ev_name = "RECORD_VERSIONED" if action == "SUPERSEDE" else "RECORD_INGESTED"
        self.audit.append(
            ev_name,
            object_type="signal",
            object_id=sig_id,
            payload={"source_type": str(source_type), "source_record_id": rec_id, "version": sig.version},
            sim_time=utc_now,
        )

    def _set_aside_unreadable(
        self, row: Any, source_type: SourceType, utc_now: datetime, exc: Exception, result: IngestResult
    ) -> None:
        """Quarantine a record that raised while being processed, so it is visible instead of fatal."""
        text = repr(row)[:2000]
        checksum = compute_checksum({"unreadable": text})
        rec_id = f"UNREADABLE-{checksum[:12]}"
        raw_id = make_raw_id(source_type, rec_id, 1, checksum)
        reasons = [f"PROCESSING_ERROR:{type(exc).__name__}"]
        self.repos.raw.insert(
            RawRecord(
                raw_id=raw_id,
                source_type=source_type,
                source_system="unknown",
                source_record_id=rec_id,
                version=1,
                payload={"unreadable": mask_payload({"text": text})[0]["text"]},
                event_time=utc_now,
                available_at=utc_now,
                ingested_tick=utc_now,
                checksum=checksum,
                status="QUARANTINED",
                quarantine_reasons=reasons,
            )
        )
        result.quarantined.append(
            QuarantineItem(source_record_id=rec_id, source_type=source_type, raw_id=raw_id, reasons=reasons)
        )
        self.audit.append(
            "RECORD_QUARANTINED",
            object_type="raw_record",
            object_id=raw_id,
            payload={"source_record_id": rec_id, "reasons": reasons},
            sim_time=utc_now,
        )

    def _ingest_telemetry_fast(
        self,
        rows: list[dict[str, Any]],
        *,
        sim_now: datetime,
        from_api: bool,
    ) -> IngestResult:
        """Vectorised pandas ingestion path for high-volume TELEMETRY (PLAN.md §10.2)."""
        result = IngestResult()
        rows = [{k: v for k, v in row.items() if k is not None} for row in rows]
        df = pd.DataFrame(rows)
        if len(df) == 0:
            return result
        # A missing column, or a list or object where one value belongs, becomes an empty cell and is quarantined below.
        for column in ("ts", "app_id", "metric_id", "value"):
            allowed = (str, datetime) if column == "ts" else (str, int, float)
            if column not in df.columns:
                df[column] = None
            df[column] = df[column].astype(object).map(lambda v, ok=allowed: v if isinstance(v, ok) else None)

        metric_specs = self._get_metric_specs()
        # format="ISO8601" accepts every ISO spelling row by row; without it pandas copies the first row's spelling
        # and silently rejects the rest.
        df["ts_parsed"] = pd.to_datetime(df["ts"], format="ISO8601", utc=True, errors="coerce")
        if "available_at" in df.columns:
            df["avail_parsed"] = pd.to_datetime(df["available_at"], format="ISO8601", utc=True, errors="coerce").fillna(df["ts_parsed"])
        else:
            df["avail_parsed"] = df["ts_parsed"]

        if from_api:
            now_ts = pd.Timestamp(sim_now)
            df["avail_parsed"] = df["avail_parsed"].where(df["avail_parsed"] <= now_ts, now_ts)

        df["val_num"] = pd.to_numeric(df["value"], errors="coerce")
        is_empty_val = df["value"].isna() | (df["value"].astype(str).str.strip() == "")
        bad_non_num = (~is_empty_val) & df["val_num"].isna()
        is_inf = df["val_num"].apply(lambda v: isinstance(v, float) and math.isinf(v))
        bad_ts = df["ts_parsed"].isna() | (df["ts_parsed"] > pd.Timestamp(self.sim_end))
        bad_keys = df["app_id"].isna() | (df["app_id"].astype(str).str.strip() == "") | df["metric_id"].isna()
        invalid_mask = bad_ts | bad_keys | bad_non_num | is_inf

        for idx in df.index[invalid_mask]:
            row = rows[int(idx)]
            reasons = []
            if bool(bad_ts.loc[idx]):
                reasons.append("INVALID_TIMESTAMP")
            if bool(bad_keys.loc[idx]):
                reasons.append("MISSING_TELEMETRY_KEY")
            if bool(bad_non_num.loc[idx]) or bool(is_inf.loc[idx]):
                reasons.append("INVALID_NUMERIC_VALUE")
            rec_id = f"{row.get('app_id', '')}:{row.get('metric_id', '')}:{row.get('ts', '')}"
            checksum = compute_checksum(row)
            raw_id = make_raw_id(SourceType.TELEMETRY, rec_id, 1, checksum)
            self.repos.raw.insert(
                RawRecord(
                    raw_id=raw_id,
                    source_type=SourceType.TELEMETRY,
                    source_system="apm",
                    source_record_id=rec_id,
                    version=1,
                    payload=row,
                    event_time=sim_now,
                    available_at=sim_now,
                    ingested_tick=sim_now,
                    checksum=checksum,
                    status="QUARANTINED",
                    quarantine_reasons=reasons,
                )
            )
            result.quarantined.append(
                QuarantineItem(source_record_id=rec_id, source_type=SourceType.TELEMETRY, raw_id=raw_id, reasons=reasons)
            )
            result.telemetry_rejected += 1

        valid_df = df.loc[~invalid_mask].copy()
        if valid_df.empty:
            return result

        # Dedupe on (metric_id, entity_id, ts) within batch
        valid_df = valid_df.drop_duplicates(subset=["metric_id", "app_id", "ts_parsed"], keep="last")

        bulk_points: list[dict[str, Any]] = []
        for row in valid_df.itertuples(index=False):
            eid = str(row.app_id).strip()
            mid = str(row.metric_id).strip()
            unit = str(getattr(row, "unit", "") or "").strip()
            val: float | None = None if pd.isna(row.val_num) else float(row.val_num)

            spec = metric_specs.get((eid, mid))
            if spec is not None and val is not None:
                expected_unit = spec["unit"]
                if expected_unit == "ms" and (unit in {"s", "sec", "seconds"} or (not unit and val < 5.0 and spec["baseline_mean"] >= 50.0)):
                    val = val * 1000.0
                    unit = "ms"
                elif expected_unit == "pct" and unit in {"ratio", "fraction"}:
                    val = val * 100.0
                    unit = "pct"
                if not unit:
                    unit = expected_unit
                min_v = spec.get("min_val")
                max_v = spec.get("max_val")
                if min_v is not None and val < float(min_v):
                    val = float(min_v)
                if max_v is not None and expected_unit == "pct" and float(max_v) <= 100.0 and val > float(max_v):
                    val = float(max_v)

            ts_dt = row.ts_parsed.to_pydatetime()
            av_dt = row.avail_parsed.to_pydatetime()
            bulk_points.append(
                {
                    "metric_id": mid,
                    "entity_id": eid,
                    "ts": serialize_utc(ts_dt),
                    "value": val,
                    "unit": unit,
                    "available_at": serialize_utc(av_dt),
                }
            )
            result.touched_series.add((mid, eid))

        self.repos.timeseries.bulk_upsert(bulk_points)
        result.telemetry_rows = len(bulk_points)

        self.audit.append(
            "TELEMETRY_BATCH_INGESTED",
            object_type="timeseries",
            object_id=serialize_utc(sim_now),
            payload={
                "rows": result.telemetry_rows,
                "rejected": result.telemetry_rejected,
                "series": len(result.touched_series),
            },
            sim_time=sim_now,
        )
        return result
