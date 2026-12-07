"""Theil-Sen risk trajectory extrapolation on log-odds history (RW-02)."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from scipy.stats import theilslopes

from riskweave.models.common import HypothesisState
from riskweave.models.detection import HypothesisSnapshot


def _logit(p: float) -> float:
    pc = min(max(float(p), 1e-4), 1.0 - 1e-4)
    return math.log(pc / (1.0 - pc))


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-x))
    ex = math.exp(x)
    return ex / (1.0 + ex)


def forecast_trajectory(
    snapshots: Sequence[HypothesisSnapshot],
    rules: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Estimate non-binding ETA to emerging threshold using Theil-Sen regression on logit(p_mid)."""
    if not snapshots:
        return None
    ordered = sorted(snapshots, key=lambda s: s.tick)
    latest = ordered[-1]
    if latest.state not in {HypothesisState.WATCH, HypothesisState.NEEDS_INVESTIGATION}:
        return {
            "slope_per_day": 0.0,
            "eta_days": None,
            "eta_label": "Not applicable (already emerging, resolving, or inactive)",
            "basis_ticks": [s.tick.strftime("%Y-%m-%d") for s in ordered[-1:]],
            "method": "theil-sen on logit",
            "note": "Trend extrapolation only; never modifies state.",
            "projected_points": [],
        }

    cfg = (rules or {}).get("forecast", {})
    k = int(cfg.get("k", 7))
    min_snaps = int(cfg.get("min_snapshots", 4))
    alpha = float(cfg.get("alpha", 0.80))
    max_days = int(cfg.get("max_days", 14))
    theta_emerge = float((rules or {}).get("thresholds", {}).get("emerge", 0.70))

    window = ordered[-k:]
    if len(window) < min_snaps:
        return {
            "slope_per_day": 0.0,
            "eta_days": None,
            "eta_label": "Insufficient history for trend extrapolation",
            "basis_ticks": [s.tick.strftime("%Y-%m-%d") for s in window],
            "method": "theil-sen on logit",
            "note": "Trend extrapolation only; never modifies state.",
            "projected_points": [],
        }

    t0 = window[0].tick
    x = np.array([(s.tick - t0).total_seconds() / 86400.0 for s in window], dtype=float)
    y = np.array([_logit(s.p_mid) for s in window], dtype=float)
    if np.ptp(x) <= 0.0:
        return None

    res = theilslopes(y, x, alpha=alpha)
    slope = float(res.slope)
    low_slope = float(res.low_slope)
    high_slope = float(res.high_slope)
    basis = [
        s.tick.strftime("%Y-%m-%d") + ("*" if getattr(s, "recomputed_due_to_late", None) else "")
        for s in window
    ]

    if not math.isfinite(low_slope) or low_slope <= 0.0 or slope <= 0.0:
        return {
            "slope_per_day": round(slope, 4),
            "eta_days": None,
            "eta_label": "Stable / falling (no clear upward slope)",
            "basis_ticks": basis,
            "method": "theil-sen on logit",
            "note": "Trend extrapolation, not a prediction.",
            "projected_points": [],
        }

    target_logit = _logit(theta_emerge)
    logit_now = float(y[-1])
    if logit_now >= target_logit:
        eta_range = [1, 1]
        eta_label = "Threshold already reached in logit; awaiting gates/bounds"
    else:
        gap = target_logit - logit_now
        hi_d = min(max_days + 1, int(math.ceil(gap / max(low_slope, 1e-6))))
        lo_d = max(1, int(math.floor(gap / max(high_slope if math.isfinite(high_slope) and high_slope > 0 else slope, 1e-6))))
        if lo_d > max_days:
            eta_range = None
            eta_label = f">{max_days} days at current trend"
        else:
            hi_clipped = min(max_days, max(lo_d, hi_d))
            eta_range = [min(lo_d, hi_clipped), hi_clipped]
            eta_label = f"May reach threshold in {eta_range[0]}-{eta_range[1]} days (trend extrapolation, not a prediction)"

    # Build up to 5 projected points for timeline chart
    from datetime import timedelta

    projected_points = []
    for step_d in range(1, min(6, max_days + 1)):
        p_proj = _sigmoid(logit_now + slope * step_d)
        projected_points.append(
            {
                "tick": (latest.tick + timedelta(days=step_d)).isoformat().replace("+00:00", "Z"),
                "p_mid": round(p_proj, 4),
            }
        )

    return {
        "slope_per_day": round(slope, 4),
        "eta_days": eta_range,
        "eta_label": eta_label,
        "basis_ticks": basis,
        "method": "theil-sen on logit",
        "note": "Trend extrapolation, not a prediction.",
        "projected_points": projected_points,
    }
