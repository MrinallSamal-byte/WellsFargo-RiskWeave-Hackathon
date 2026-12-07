"""Reference loader and deterministic bitemporal ArrivalQueue (PLAN.md §10.1, AGENTS.md §5)."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from riskweave.ingest.mapper import load_source_mappings
from riskweave.models.common import EntityType, SourceType, ensure_utc
from riskweave.models.records import Entity


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load_reference(dataset_dir: str | Path) -> list[Entity]:
    """Load all reference CSVs from dataset_dir/reference into canonical Entity objects."""
    ref_dir = Path(dataset_dir) / "reference"
    entities: list[Entity] = []

    dep_map: dict[str, list[dict[str, str]]] = {}
    for r in _read_csv_rows(ref_dir / "app_dependencies.csv"):
        dep_map.setdefault(r["from_id"], []).append({"to_id": r["to_id"], "type": r["dependency_type"]})

    proc_map: dict[str, list[str]] = {}
    for r in _read_csv_rows(ref_dir / "app_process_map.csv"):
        proc_map.setdefault(r["app_id"], []).append(r["process_id"])

    ctrl_mitigates: dict[str, list[str]] = {}
    ctrl_operates: dict[str, list[str]] = {}
    for r in _read_csv_rows(ref_dir / "control_mappings.csv"):
        if r["relation"] == "MITIGATES":
            ctrl_mitigates.setdefault(r["control_id"], []).append(r["target_id"])
        elif r["relation"] == "OPERATES_ON":
            ctrl_operates.setdefault(r["control_id"], []).append(r["target_id"])

    metric_defs: dict[str, list[dict[str, Any]]] = {}
    for r in _read_csv_rows(ref_dir / "metric_definitions.csv"):
        metric_defs.setdefault(r["app_id"], []).append(
            {
                "metric_id": r["metric_id"],
                "unit": r["unit"],
                "direction": r["direction"],
                "baseline_mean": float(r["baseline_mean"]),
                "baseline_std": float(r["baseline_std"]),
                "min_mad": float(r["min_mad"]),
                "min_val": float(r["min_val"]),
                "max_val": float(r["max_val"]),
            }
        )

    for r in _read_csv_rows(ref_dir / "org_units.csv"):
        entities.append(Entity(entity_id=r["org_unit_id"], entity_type=EntityType.ORG_UNIT, name=r["name"]))

    for r in _read_csv_rows(ref_dir / "applications.csv"):
        aid = r["app_id"]
        entities.append(
            Entity(
                entity_id=aid,
                entity_type=EntityType.APPLICATION,
                name=r["name"],
                attributes={
                    "criticality": int(r["criticality"]),
                    "tier": r["tier"],
                    "owner_ou": r["owner_ou"],
                    "notes": r.get("notes", ""),
                    "depends_on": dep_map.get(aid, []),
                    "supports": proc_map.get(aid, []),
                    "metrics": metric_defs.get(aid, []),
                },
            )
        )

    for r in _read_csv_rows(ref_dir / "processes.csv"):
        entities.append(
            Entity(
                entity_id=r["process_id"],
                entity_type=EntityType.PROCESS,
                name=r["name"],
                attributes={"criticality": int(r["criticality"])},
            )
        )

    for r in _read_csv_rows(ref_dir / "vendors.csv"):
        entities.append(
            Entity(
                entity_id=r["vendor_id"],
                entity_type=EntityType.VENDOR,
                name=r["name"],
                attributes={"service": r["service"], "criticality": int(r["criticality"])},
            )
        )

    for r in _read_csv_rows(ref_dir / "risk_themes.csv"):
        entities.append(
            Entity(
                entity_id=r["theme_id"],
                entity_type=EntityType.RISK_THEME,
                name=r["name"],
                attributes={"description": r["description"], "appetite": r["appetite"]},
            )
        )

    for r in _read_csv_rows(ref_dir / "failure_modes.csv"):
        entities.append(
            Entity(
                entity_id=r["fm_id"],
                entity_type=EntityType.FAILURE_MODE,
                name=r["name"],
                attributes={
                    "theme_id": r["theme_id"],
                    "description": r["description"],
                    "keywords": [k.strip() for k in r["keywords"].split(";") if k.strip()],
                    "typical_signals": [s.strip() for s in r["typical_signals"].split(";") if s.strip()],
                },
            )
        )

    for r in _read_csv_rows(ref_dir / "controls.csv"):
        cid = r["control_id"]
        entities.append(
            Entity(
                entity_id=cid,
                entity_type=EntityType.CONTROL,
                name=r["name"],
                attributes={
                    "control_type": r["control_type"],
                    "frequency_days": int(r["frequency_days"]),
                    "owner_ou": r["owner_ou"],
                    "mitigates": ctrl_mitigates.get(cid, []),
                    "operates_on": ctrl_operates.get(cid, []),
                },
            )
        )

    for r in _read_csv_rows(ref_dir / "kri_definitions.csv"):
        entities.append(
            Entity(
                entity_id=r["kri_id"],
                entity_type=EntityType.KRI_DEFINITION,
                name=r["name"],
                attributes={
                    "unit": r["unit"],
                    "direction": r["direction"],
                    "amber": float(r["amber"]),
                    "red": float(r["red"]),
                    "frequency": r["frequency"],
                    "monitors": [m.strip() for m in r["monitors"].split(";") if m.strip()],
                },
            )
        )

    return entities


class ArrivalQueue:
    """In-memory bitemporal arrival queue sorted by (available_at, source_type, id)."""

    def __init__(self, dataset_dir: str | Path, config_dir: str | Path = "code/config") -> None:
        self.dataset_dir = Path(dataset_dir)
        self.mappings = load_source_mappings(config_dir)
        self._items: list[tuple[datetime, str, str, dict[str, Any]]] = []
        self._cursor: int = 0
        self._load_all()

    def _load_all(self) -> None:
        sig_dir = self.dataset_dir / "signals"
        if not sig_dir.exists():
            return
        loaded: list[tuple[datetime, str, str, dict[str, Any]]] = []
        for st_name, cfg in sorted(self.mappings.items()):
            csv_file = cfg.get("csv_file")
            if not csv_file:
                continue
            path = sig_dir / csv_file
            if not path.exists():
                continue
            avail_col = cfg["available_at_field"]
            id_col = cfg.get("id_field")
            with path.open("r", encoding="utf-8-sig") as fh:
                reader = csv.DictReader(fh)
                for idx, row in enumerate(reader):
                    avail_str = row.get(avail_col) or row.get(cfg["event_time_field"]) or ""
                    try:
                        avail_dt = ensure_utc(avail_str)
                    except Exception:  # noqa: BLE001
                        # Invalid timestamps still enter the queue at epoch so validator quarantines them
                        avail_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
                    rec_id = str(row.get(id_col, f"{idx:06d}") if id_col else f"{row.get('ts','')}:{row.get('app_id','')}:{row.get('metric_id','')}")
                    loaded.append((avail_dt, st_name, rec_id, row))
        loaded.sort(key=lambda item: (item[0], item[1], item[2]))
        self._items = loaded
        self._cursor = 0

    def push(self, source_type: SourceType, records: list[dict[str, Any]], *, default_available_at: datetime) -> None:
        """Insert live API records into the arrival queue maintaining sorted order."""
        cfg = self.mappings[str(source_type)]
        avail_col = cfg["available_at_field"]
        id_col = cfg.get("id_field")
        new_entries: list[tuple[datetime, str, str, dict[str, Any]]] = []
        for idx, row in enumerate(records):
            avail_raw = row.get(avail_col) or row.get("available_at")
            if avail_raw:
                try:
                    dt = ensure_utc(avail_raw)
                except Exception:  # noqa: BLE001
                    dt = default_available_at
            else:
                dt = default_available_at
            rec_id = str(row.get(id_col, f"LIVE-{idx}") if id_col else f"LIVE-{idx}")
            new_entries.append((dt, str(source_type), rec_id, dict(row)))
        remaining = self._items[self._cursor :] + new_entries
        remaining.sort(key=lambda item: (item[0], item[1], item[2]))
        self._items = self._items[: self._cursor] + remaining

    def pop_until(self, t: datetime) -> dict[SourceType, list[dict[str, Any]]]:
        """Return all records with available_at <= t grouped by SourceType."""
        utc_t = ensure_utc(t)
        out: dict[SourceType, list[dict[str, Any]]] = {}
        n = len(self._items)
        while self._cursor < n and self._items[self._cursor][0] <= utc_t:
            _, st_name, _, row = self._items[self._cursor]
            st = SourceType(st_name)
            out.setdefault(st, []).append(row)
            self._cursor += 1
        return out

    def remaining_count(self) -> int:
        return max(0, len(self._items) - self._cursor)
