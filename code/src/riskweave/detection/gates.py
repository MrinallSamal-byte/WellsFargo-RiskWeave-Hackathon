"""Detection gates G1–G6 preventing single-event or single-source alerts (PLAN.md §13.7)."""

from __future__ import annotations

from typing import Any

from riskweave.detection.features import FeatureResult
from riskweave.models.detection import GateResults


def evaluate_gates(feat: FeatureResult, rules: dict[str, Any]) -> GateResults:
    """Evaluate gates G1–G6 against rules.yaml thresholds."""
    g_cfg = rules.get("gates", {})
    min_items = int(g_cfg.get("min_items", 3))
    min_types_em = int(g_cfg.get("min_types_emerging", 3))
    min_span = float(g_cfg.get("min_span_days", 3))
    max_share = float(g_cfg.get("max_single_share", 0.60))
    max_counter = float(g_cfg.get("max_counter", 0.60))

    g1 = feat.n_items_w01 >= min_items
    g2 = feat.n_types >= min_types_em
    g3 = feat.span_days >= min_span
    g4 = feat.max_single_share <= max_share
    g5 = feat.features.get("f_counter", 0.0) < max_counter
    g6 = feat.non_derived_count >= 1

    reasons: list[str] = []
    if not g1:
        reasons.append(f"G1: needs >= {min_items} supporting items (has {feat.n_items_w01})")
    if not g2:
        reasons.append(f"G2: needs >= {min_types_em} independent source types (has {feat.n_types})")
    if not g3:
        reasons.append(f"G3: needs >= {min_span:.0f} day evidence span (has {feat.span_days:.1f}d)")
    if not g4:
        reasons.append(f"G4: single item dominates weight ({feat.max_single_share:.2f} > {max_share:.2f})")
    if not g5:
        reasons.append(f"G5: counter-evidence too strong (f_counter={feat.features.get('f_counter', 0.0):.2f})")
    if not g6:
        reasons.append("G6: requires at least one non-derived record beyond telemetry episodes")

    acute_note = (not g4) and feat.n_items_w01 >= 1
    return GateResults(
        G1=g1,
        G2=g2,
        G3=g3,
        G4=g4,
        G5=g5,
        G6=g6,
        reasons=reasons,
        acute_event_note=acute_note,
    )
