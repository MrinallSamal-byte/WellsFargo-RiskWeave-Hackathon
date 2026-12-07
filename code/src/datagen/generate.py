"""CLI entry point for synthetic dataset generation (PLAN.md §9.6)."""

from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np

from datagen.baseline import generate_baseline
from datagen.context import NUM_DAYS, DataGenContext, day_dt, iso_z
from datagen.noise import apply_false_leads
from datagen.reference import build_reference_tables
from datagen.scenarios import scn1_ato, scn2_cap, scn3_campaign, scn4_vendor, scn5_dup
from datagen.writer import write_evaluation_files, write_synthetic_dataset


_SIGNAL_LISTS = (
    "issues", "ores", "incidents", "control_tests", "defects", "kri_observations",
    "security_alerts", "complaints", "changes", "business_events",
)


def _apply_story(ctx: DataGenContext, story_id: str, module: Any) -> None:
    """Apply one story and mark what it added or changed, so the answer sheet can say which records are its own."""
    rows_before = {name: [dict(row) for row in getattr(ctx, name)] for name in _SIGNAL_LISTS}
    series_before = {key: data["values"].copy() for key, data in ctx.telemetry.items()}
    module.apply(ctx)
    for name in _SIGNAL_LISTS:
        before = rows_before[name]
        for index, row in enumerate(getattr(ctx, name)):
            if index >= len(before) or row != before[index]:
                row["_story"] = story_id
    changed: list[dict[str, str]] = []
    for (app_id, metric_id), data in sorted(ctx.telemetry.items()):
        old, new = series_before[(app_id, metric_id)], data["values"]
        hours = np.flatnonzero(~((old == new) | (np.isnan(old) & np.isnan(new))))
        if hours.size:
            start = day_dt(1, hour=0)
            changed.append({
                "series": f"{app_id}:{metric_id}",
                "from": iso_z(start + timedelta(hours=int(hours[0]))),
                "to": iso_z(start + timedelta(hours=int(hours[-1]))),
            })
    ctx.planted_series[story_id] = changed


def generate_dataset(
    *,
    seed: int = 42,
    out_dir: str | Path = "code/data/synthetic",
    eval_out: str | Path = "code/data/evaluation",
    variant: int | None = None,
    jitter_days: int = 0,
    noise_scale: float = 1.0,
    drop_source: str | None = None,
    num_days: int = NUM_DAYS,
    telemetry_profile: str = "full",
    scenario_offsets: dict[str, int] | None = None,
    scenarios: list[str] | None = None,
) -> DataGenContext:
    """Generate deterministic reference, signal, and evaluation files."""
    effective_seed = seed if variant is None else (seed + int(variant) * 1009)
    rng = np.random.Generator(np.random.PCG64(effective_seed))
    ctx = DataGenContext(
        seed=effective_seed,
        rng=rng,
        jitter_days=jitter_days,
        noise_scale=noise_scale,
        variant=variant,
        drop_source=drop_source,
        num_days=int(num_days),
        telemetry_profile=telemetry_profile,
        scenario_offsets=dict(scenario_offsets or {}),
        scenarios_enabled=set(scenarios) if scenarios is not None else None,
    )
    refs = build_reference_tables()
    generate_baseline(ctx, refs)
    for sid, mod in (("SCN-1", scn1_ato), ("SCN-2", scn2_cap), ("SCN-3", scn3_campaign), ("SCN-4", scn4_vendor), ("SCN-5", scn5_dup)):
        if ctx.scenarios_enabled is None or sid in ctx.scenarios_enabled:
            _apply_story(ctx, sid, mod)
    apply_false_leads(ctx)

    write_synthetic_dataset(ctx, refs, Path(out_dir))
    write_evaluation_files(ctx, Path(eval_out))
    return ctx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate RiskWeave synthetic dataset")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default="code/data/synthetic")
    parser.add_argument("--eval-out", default="code/data/evaluation")
    parser.add_argument("--variant", type=int, default=None)
    parser.add_argument("--jitter-days", type=int, default=0)
    parser.add_argument("--noise-scale", type=float, default=1.0)
    parser.add_argument("--drop-source", default=None)
    parser.add_argument("--days", type=int, default=NUM_DAYS, help="Timeline length in days (>= 70; default 70)")
    parser.add_argument("--telemetry-profile", choices=["full", "lean"], default="full")
    parser.add_argument("--scenario-offsets", default="", help='Per-scenario day offsets, e.g. "SCN-1=14,SCN-4=7"')
    parser.add_argument("--scenarios", default=None, help='Scenarios to plant, e.g. "SCN-3" (default: all)')
    args = parser.parse_args(argv)
    if args.days < NUM_DAYS:
        parser.error(f"--days must be >= {NUM_DAYS} (scenarios run through D{NUM_DAYS})")

    generate_dataset(
        seed=args.seed,
        out_dir=args.out,
        eval_out=args.eval_out,
        variant=args.variant,
        jitter_days=args.jitter_days,
        noise_scale=args.noise_scale,
        drop_source=args.drop_source,
        num_days=args.days,
        telemetry_profile=args.telemetry_profile,
        scenario_offsets={k.strip(): int(v) for k, v in (kv.split("=") for kv in args.scenario_offsets.split(",") if kv.strip())},
        scenarios=[x.strip() for x in args.scenarios.split(",")] if args.scenarios else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
