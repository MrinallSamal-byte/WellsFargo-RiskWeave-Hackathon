"""Simulation clock with ISO duration parsing (PLAN.md §19)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from riskweave.models.common import ensure_utc

_DURATION_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?$")


def parse_iso_step(step: str) -> timedelta:
    """Parse ISO-8601 duration strings like P1D, PT1H, PT6H into timedelta."""
    m = _DURATION_RE.match(step.strip().upper())
    if not m:
        raise ValueError(f"Unsupported SIM_STEP ISO duration: {step!r}")
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    minutes = int(m.group(3) or 0)
    delta = timedelta(days=days, hours=hours, minutes=minutes)
    if delta <= timedelta(0):
        raise ValueError(f"SIM_STEP must be positive, got {step!r}")
    return delta


@dataclass
class SimClock:
    """Deterministic simulation clock persisted in sim_state."""

    start: datetime
    end: datetime
    step: str = "P1D"
    now: datetime | None = None

    def __post_init__(self) -> None:
        self.start = ensure_utc(self.start)
        self.end = ensure_utc(self.end)
        self.step_delta = parse_iso_step(self.step)
        self.now = ensure_utc(self.now) if self.now is not None else self.start

    def next_tick(self) -> datetime | None:
        """Return the next tick timestamp clamped to end, or None if already at end."""
        assert self.now is not None
        if self.now >= self.end:
            return None
        candidate = self.now + self.step_delta
        return min(candidate, self.end)

    def advance(self) -> datetime | None:
        nxt = self.next_tick()
        if nxt is not None:
            self.now = nxt
        return nxt

    def reset(self) -> None:
        self.now = self.start
