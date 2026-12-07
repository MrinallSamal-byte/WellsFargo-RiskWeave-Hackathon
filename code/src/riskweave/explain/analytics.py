"""Counts behind the UI charts (PLAN.md §22). Pure aggregation of records already visible at ``sim_now``."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Sequence

from riskweave.models.records import Signal

SEVERITY_BANDS = ("0-20%", "20-40%", "40-60%", "60-80%", "80-100%")


def signal_overview(signals: Sequence[Signal], *, sim_now: datetime, top: int = 10) -> dict[str, Any]:
    """Records per day and per source, severity spread, busiest entities and data-quality counts."""
    by_day: dict[str, Counter[str]] = {}
    by_source: Counter[str] = Counter()
    by_entity: Counter[str] = Counter()
    severity = [0] * len(SEVERITY_BANDS)
    late = retracted = unresolved = 0
    for s in signals:
        if s.available_at > sim_now:
            continue
        source = str(s.source_type)
        by_day.setdefault(s.event_time.date().isoformat(), Counter())[source] += 1
        by_source[source] += 1
        for ref in sorted({eid for ids in s.entity_refs.values() for eid in ids}):
            by_entity[ref] += 1
        severity[min(len(severity) - 1, max(0, int(float(s.severity) * len(severity))))] += 1
        late += "LATE_ARRIVAL" in s.flags
        unresolved += "UNRESOLVED_ENTITY" in s.flags
        retracted += bool(s.retracted)

    days: list[dict[str, Any]] = []
    if by_day:
        day = datetime.fromisoformat(min(by_day)).date()
        last = datetime.fromisoformat(max(by_day)).date()
        while day <= last:  # keep empty days so gaps are visible
            counts = by_day.get(day.isoformat(), Counter())
            days.append({"date": day.isoformat(), "total": sum(counts.values()), "by_source": dict(sorted(counts.items()))})
            day += timedelta(days=1)

    def ranked(counter: Counter[str]) -> list[dict[str, Any]]:
        return [{"key": k, "count": n} for k, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]

    return {
        "total": sum(by_source.values()),
        "by_day": days,
        "by_source": ranked(by_source),
        "top_entities": ranked(by_entity)[:top],
        "severity": [{"band": band, "count": n} for band, n in zip(SEVERITY_BANDS, severity)],
        "late": late,
        "retracted": retracted,
        "unresolved": unresolved,
    }


def audit_overview(rows: Sequence[tuple[str, str, str, int]]) -> dict[str, Any]:
    """Summarise grouped audit rows of (day, event_type, actor, count)."""
    by_day: Counter[str] = Counter()
    by_type: Counter[str] = Counter()
    by_actor: Counter[str] = Counter()
    for day, event_type, actor, count in rows:
        by_day[day] += count
        by_type[event_type] += count
        by_actor[actor] += count

    def ranked(counter: Counter[str]) -> list[dict[str, Any]]:
        return [{"key": k, "count": n} for k, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]

    return {
        "total": sum(by_type.values()),
        "by_day": [{"date": d, "count": by_day[d]} for d in sorted(by_day)],
        "by_type": ranked(by_type),
        "by_actor": ranked(by_actor),
    }
