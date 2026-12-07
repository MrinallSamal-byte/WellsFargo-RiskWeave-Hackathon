"""Shared dataset generation context, date helpers, and telemetry buffers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

DAY1 = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
NUM_DAYS = 70
# Official dataset spec (Challenge_Overview.md §5): 90-day window, quiet baseline before Day 35.
OFFICIAL_DAYS = 90
# Version A timing: SCN-1 (account takeover) starts D36 and SCN-4 (ambiguous vendor) D35; SCN-2/3/5 already start
# after Day 35. Multiples of 7 keep weekly KRI and control-test cadences aligned.
MAIN_SCENARIO_OFFSETS: dict[str, int] = {"SCN-1": 14, "SCN-4": 7}


def day_dt(day_num: int, hour: int = 9, minute: int = 0) -> datetime:
    """Convert 1-based day index (D1..D70) to UTC datetime."""
    return DAY1 + timedelta(days=day_num - 1, hours=hour, minutes=minute)


def iso_z(dt: datetime | None) -> str:
    """Format a UTC datetime as ISO-8601 with trailing Z, or empty string if None."""
    if dt is None:
        return ""
    utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc.isoformat().replace("+00:00", "Z")


@dataclass
class DataGenContext:
    """Mutable container accumulating synthetic records across baseline, scenarios, and noise."""

    seed: int
    rng: np.random.Generator
    jitter_days: int = 0
    noise_scale: float = 1.0
    variant: int | None = None
    drop_source: str | None = None
    # Timeline length in days (default 70 = primary benchmark dataset). Scenarios keep their day indexes,
    # so a longer horizon adds a quiet post-scenario tail (recoveries, closures) after D70.
    num_days: int = NUM_DAYS
    # "full" writes every telemetry series; "lean" omits generic series no scenario touches (see LEAN_DROP)
    telemetry_profile: str = "full"
    # Per-scenario day offsets (e.g. {"SCN-1": 14}) applied on top of jitter; scenario windows in the
    # evaluation file move with them. Use multiples of 7 so weekly KRI/control cadences stay aligned.
    scenario_offsets: dict[str, int] = field(default_factory=dict)
    # Which records and telemetry series each story planted or changed. Written to the evaluation-only answer sheet.
    planted_records: dict[str, list[str]] = field(default_factory=dict)
    planted_series: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    # Scenarios to plant (None = all). The null dataset version plants only decoys.
    scenarios_enabled: set[str] | None = None

    # Signal collections (each item is a dict matching §9.2 CSV schema, plus internal _key if cross-referenced)
    issues: list[dict[str, Any]] = field(default_factory=list)
    ores: list[dict[str, Any]] = field(default_factory=list)
    incidents: list[dict[str, Any]] = field(default_factory=list)
    control_tests: list[dict[str, Any]] = field(default_factory=list)
    defects: list[dict[str, Any]] = field(default_factory=list)
    kri_observations: list[dict[str, Any]] = field(default_factory=list)
    security_alerts: list[dict[str, Any]] = field(default_factory=list)
    complaints: list[dict[str, Any]] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    business_events: list[dict[str, Any]] = field(default_factory=list)

    # Telemetry matrix: (app_id, metric_id) -> dict with 'unit' and 1680-length float array (NaN allowed)
    telemetry: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)

    # Scenario day shift tracking for variant evaluation output
    scenario_shifts: dict[str, int] = field(default_factory=dict)

    def reported_after(self, event_dt: datetime, *, min_hours: float = 0.25, max_hours: float = 6.0) -> datetime:
        """Sample a realistic causal reported_at >= event_dt (lognormal delay)."""
        delay_h = float(np.clip(self.rng.lognormal(mean=0.0, sigma=0.7), min_hours, max_hours))
        return event_dt + timedelta(minutes=int(round(delay_h * 60)))

    def pick(self, pool: list[str]) -> str:
        """Deterministically choose one string from a non-empty pool."""
        return pool[int(self.rng.integers(0, len(pool)))]

    def maybe_wrong_category(self, true_cat: str, alt_cats: list[str], prob: float = 0.08) -> str:
        """Introduce ~8% realistic category mislabelling per PLAN.md §9.2."""
        if float(self.rng.random()) < prob:
            choices = [c for c in alt_cats if c != true_cat]
            if choices:
                return self.pick(choices)
        return true_cat
