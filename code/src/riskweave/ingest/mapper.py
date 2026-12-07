"""Config-driven source mapping from raw dicts to intermediate fields (PLAN.md §10.2)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from riskweave.models.common import SourceType


def load_source_mappings(config_dir: str | Path) -> dict[str, Any]:
    path = Path(config_dir) / "source_mappings.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data.get("sources", {})


def load_severity_maps(config_dir: str | Path) -> dict[str, Any]:
    path = Path(config_dir) / "severity_maps.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def map_raw_record(
    raw: dict[str, Any],
    source_type: SourceType,
    mappings: dict[str, Any],
) -> dict[str, Any]:
    """Extract canonical intermediate fields from a raw CSV/JSON dict via source_mappings.yaml."""
    cfg = mappings.get(str(source_type))
    if not cfg:
        raise ValueError(f"No mapping configured for source_type={source_type}")

    record_id = str(raw.get(cfg["id_field"], "") or "").strip()
    ver_field = cfg.get("version_field")
    raw_ver = raw.get(ver_field) if ver_field else 1
    try:
        version = int(raw_ver) if raw_ver not in (None, "") else 1
    except (TypeError, ValueError, OverflowError):
        version = 1
    if not 0 <= version <= 2**31 - 1:
        raise ValueError("record version is out of range")

    ev_field = cfg["event_time_field"]
    ev_raw = raw.get(ev_field)
    if (ev_raw is None or str(ev_raw).strip() == "") and cfg.get("fallback_event_time_field"):
        ev_raw = raw.get(cfg["fallback_event_time_field"])

    avail_raw = raw.get(cfg["available_at_field"])
    end_field = cfg.get("event_end_field")
    end_raw = raw.get(end_field) if end_field else None

    if cfg.get("title_field"):
        title = str(raw.get(cfg["title_field"], "") or "").strip()
    elif cfg.get("title_template"):
        title = str(cfg["title_template"]).format_map(SafeDict(raw)).strip()
    else:
        title = record_id

    desc_field = cfg.get("description_field")
    description = str(raw.get(desc_field, "") or "").strip() if desc_field else ""
    cat_field = cfg.get("category_field")
    category = str(raw.get(cat_field, "") or "").strip() if cat_field else None
    if category == "":
        category = None

    sev_field = cfg.get("severity_field")
    severity_raw = str(raw.get(sev_field, "") or "").strip() if sev_field else None
    if severity_raw == "":
        severity_raw = None

    status_field = cfg.get("status_field")
    status = str(raw.get(status_field, "") or "").strip() if status_field else None
    if status == "":
        status = None

    entity_refs: dict[str, list[str]] = {}
    for ref_type, spec in (cfg.get("entity_refs") or {}).items():
        found = raw.get(spec["field"])
        sep = spec.get("split")
        if isinstance(found, (list, tuple)):  # JSON senders pass a list rather than a delimited string
            parts = [str(p).strip() for p in found if p is not None and str(p).strip()]
        else:
            val = str(found or "").strip()
            if sep == ",":
                parts = [p.strip() for p in re.split(r"[;,|]", val) if p.strip()]
            elif sep:
                parts = [p.strip() for p in val.split(sep) if p.strip()]
            else:
                parts = [val] if val else []
        if parts:
            entity_refs[ref_type] = parts

    metrics: dict[str, Any] = {}
    for out_key, col in (cfg.get("metrics") or {}).items():
        v = raw.get(col)
        if v not in (None, ""):
            metrics[out_key] = v

    return {
        "source_system": str(raw.get("source_system") or cfg.get("source_system") or "unknown"),
        "source_record_id": record_id,
        "version": version,
        "event_time_raw": ev_raw,
        "available_at_raw": avail_raw,
        "event_end_raw": end_raw,
        "title": title,
        "description": description,
        "category": category,
        "severity_raw": severity_raw,
        "severity_map_name": cfg.get("severity_map", ""),
        "status": status,
        "entity_refs": entity_refs,
        "metrics_raw": metrics,
        "channel": str(raw.get("channel") or "").strip(),
        "resolution_code": str(raw.get("resolution_code") or "").strip(),
        "payload": dict(raw),
    }
