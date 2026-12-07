"""EWMA control chart over standardized z-scores (PLAN.md §12)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class EwmaResult:
    values: list[float]
    alarm_indices: list[int]
    ucl: float


def run_ewma(
    z_values: Sequence[float],
    *,
    lam: float = 0.3,
    l_width: float = 3.0,
    direction: str = "up_is_bad",
) -> EwmaResult:
    """Exponentially weighted moving average control chart."""
    sigma_ewma = math.sqrt(lam / (2.0 - lam))
    ucl = l_width * sigma_ewma
    ewma_vals: list[float] = []
    alarms: list[int] = []
    e = 0.0
    for idx, z in enumerate(z_values):
        e = lam * float(z) + (1.0 - lam) * e
        ewma_vals.append(e)
        if direction == "up_is_bad" and e > ucl:
            alarms.append(idx)
        elif direction == "down_is_bad" and e < -ucl:
            alarms.append(idx)
        elif direction == "both" and abs(e) > ucl:
            alarms.append(idx)
    return EwmaResult(values=ewma_vals, alarm_indices=alarms, ucl=ucl)
