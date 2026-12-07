"""Tabular CUSUM change-point detector (PLAN.md §12)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class CusumResult:
    s_pos: list[float]
    s_neg: list[float]
    alarm_indices: list[int]
    run_length: int


def run_cusum(
    z_values: Sequence[float],
    *,
    k: float = 0.5,
    h: float = 4.0,
    direction: str = "up_is_bad",
) -> CusumResult:
    """One-sided (or two-sided) tabular CUSUM over standardized z-scores."""
    s_pos_hist: list[float] = []
    s_neg_hist: list[float] = []
    alarms: list[int] = []
    s_pos = 0.0
    s_neg = 0.0
    run_len = 0

    for idx, z in enumerate(z_values):
        s_pos = max(0.0, s_pos + float(z) - k)
        s_neg = max(0.0, s_neg - float(z) - k)
        s_pos_hist.append(s_pos)
        s_neg_hist.append(s_neg)

        triggered = False
        if direction == "up_is_bad":
            triggered = s_pos > h
        elif direction == "down_is_bad":
            triggered = s_neg > h
        else:
            triggered = (s_pos > h) or (s_neg > h)

        if triggered:
            alarms.append(idx)
            run_len += 1
        else:
            run_len = 0

    return CusumResult(
        s_pos=s_pos_hist,
        s_neg=s_neg_hist,
        alarm_indices=alarms,
        run_length=run_len,
    )
