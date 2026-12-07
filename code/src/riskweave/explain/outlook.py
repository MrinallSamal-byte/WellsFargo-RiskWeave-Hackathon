"""Advisory risk score, short-term forecast and forecast track record (ADR-008, extends PLAN.md §36 RW-02).

Everything here is a pure function over what detection already produced. Nothing feeds back into scoring, gates or
states: the output is information for a person. No LLM and no randomness, so the same inputs give the same numbers.

The forecast is a statistical model of one hypothesis's own score history (robust Theil-Sen trend on log-odds,
damped, with an uncertainty band). It is not trained on any outcome data.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence

import numpy as np
from pydantic import Field
from scipy.stats import norm, poisson, theilslopes

from riskweave.models.common import InsightKind, RiskWeaveModel, serialize_utc
from riskweave.models.detection import HypothesisSnapshot
from riskweave.models.insight import Insight

# two-sided 80% band
_Z80 = 1.2816
_RATINGS = (("critical", "CRITICAL", "P1"), ("high", "HIGH", "P2"), ("medium", "MEDIUM", "P3"))


class ForecastPoint(RiskWeaveModel):
    """One projected day."""

    date: str
    p: float
    low: float
    high: float


class Forecast(RiskWeaveModel):
    """Projection of one hypothesis's confidence over the next days."""

    available: bool
    reason: str = ""
    horizon_days: int
    p_now: float
    p_expected: float | None = None
    p_low: float | None = None
    p_high: float | None = None
    chance_above_line: float | None = None
    line: float
    direction: str | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)
    path: list[ForecastPoint] = Field(default_factory=list)


class RiskOutlook(RiskWeaveModel):
    """Advisory score and forecast for one insight."""

    insight_id: str
    hypothesis_id: str
    state: str
    scored_on: str
    likelihood: float
    impact: float
    impact_parts: dict[str, float]
    control_weakness: float
    control_known: bool
    inherent_score: int
    score: int
    rating: str
    priority: str
    likelihood_level: int
    impact_level: int
    records_last_week: int
    expected_records: dict[str, float]
    drivers: list[str]
    forecast: Forecast


def _logit(p: float) -> float:
    pc = min(max(float(p), 1e-4), 1.0 - 1e-4)
    return math.log(pc / (1.0 - pc))


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def settings_for(rules: Mapping[str, Any]) -> dict[str, Any]:
    """Outlook parameters from rules.yaml ``outlook`` plus the thresholds it depends on."""
    cfg = dict(rules.get("outlook", {}))
    thresholds = rules.get("thresholds", {})
    forecast = rules.get("forecast", {})
    return {
        "horizon_days": int(cfg.get("horizon_days", 7)),
        "history_days": int(forecast.get("k", 7)),
        "damping": float(cfg.get("damping", 0.8)),
        "stale_after_days": int(cfg.get("stale_after_days", 2)),
        "min_sigma": float(cfg.get("min_sigma", 0.25)),
        "impact_weights": dict(cfg.get("impact_weights", {"observed": 0.35, "severity": 0.35, "processes": 0.30})),
        "process_cap": int(cfg.get("process_cap", 4)),
        "control_credit": float(cfg.get("control_credit", 0.4)),
        "unknown_control_weakness": float(cfg.get("unknown_control_weakness", 0.5)),
        "rating": dict(cfg.get("rating", {"critical": 60, "high": 40, "medium": 20})),
        "min_snapshots": int(forecast.get("min_snapshots", 4)),
        "alpha": float(forecast.get("alpha", 0.8)),
        "line": float(thresholds.get("emerge", 0.70)),
        "watch": float(thresholds.get("watch", 0.30)),
    }


def risk_score(
    *, likelihood: float, impact_parts: Mapping[str, float], control_weakness: float, cfg: Mapping[str, Any]
) -> dict[str, Any]:
    """Likelihood x impact (inherent), reduced by up to ``control_credit`` when controls are working (residual)."""
    weights = cfg["impact_weights"]
    total = sum(float(w) for w in weights.values()) or 1.0
    impact = _clip01(sum(float(weights[k]) * _clip01(impact_parts.get(k, 0.0)) for k in sorted(weights)) / total)
    inherent = 100.0 * _clip01(likelihood) * impact
    score = inherent * (1.0 - float(cfg["control_credit"]) * (1.0 - _clip01(control_weakness)))
    rating, priority = "LOW", "P4"
    for key, name, prio in _RATINGS:
        if round(score) >= float(cfg["rating"][key]):
            rating, priority = name, prio
            break
    return {
        "impact": round(impact, 4),
        "inherent_score": int(round(inherent)),
        "score": int(round(score)),
        "rating": rating,
        "priority": priority,
        "likelihood_level": min(5, int(_clip01(likelihood) * 5) + 1),
        "impact_level": min(5, int(impact * 5) + 1),
    }


def forecast_confidence(
    history: Sequence[HypothesisSnapshot], *, sim_now: datetime, cfg: Mapping[str, Any]
) -> Forecast:
    """Damped Theil-Sen projection on log-odds, using only snapshots at or before ``sim_now`` (no look-ahead)."""
    seen = sorted((s for s in history if s.tick <= sim_now), key=lambda s: s.tick)
    horizon, line = int(cfg["horizon_days"]), float(cfg["line"])
    shown = [{"date": s.tick.date().isoformat(), "p": round(s.p_mid, 4)} for s in seen[-21:]]
    p_now = float(seen[-1].p_mid) if seen else 0.0

    def unavailable(reason: str) -> Forecast:
        return Forecast(available=False, reason=reason, horizon_days=horizon, p_now=round(p_now, 4), line=line, history=shown)

    if not seen:
        return unavailable("No score history yet.")
    if (sim_now.date() - seen[-1].tick.date()).days > int(cfg["stale_after_days"]):
        return unavailable(f"Not re-scored since {seen[-1].tick.date().isoformat()}, so no forecast is made.")
    window = seen[-int(cfg["history_days"]) :]
    if len(window) < int(cfg["min_snapshots"]):
        return unavailable("Not enough daily history yet.")
    x = np.array([(s.tick - window[0].tick).total_seconds() / 86400.0 for s in window], dtype=float)
    if np.ptp(x) <= 0.0:
        return unavailable("Not enough daily history yet.")
    y = np.array([_logit(s.p_mid) for s in window], dtype=float)
    fit = theilslopes(y, x, alpha=float(cfg["alpha"]))
    slope = float(fit.slope)
    low, high = float(fit.low_slope), float(fit.high_slope)
    low = low if math.isfinite(low) else slope
    high = high if math.isfinite(high) else slope
    residual = y - (float(fit.intercept) + slope * x)
    sigma = max(float(cfg["min_sigma"]), 1.4826 * float(np.median(np.abs(residual - np.median(residual)))))

    damping, travelled = float(cfg["damping"]), 0.0
    path: list[ForecastPoint] = []
    mean, spread = float(y[-1]), sigma
    for day in range(1, horizon + 1):
        travelled += damping**day
        mean = float(y[-1]) + slope * travelled
        spread = math.sqrt(sigma**2 * travelled + ((high - low) / 2.0 * travelled) ** 2)
        path.append(
            ForecastPoint(
                date=(seen[-1].tick + timedelta(days=day)).date().isoformat(),
                p=round(_sigmoid(mean), 4),
                low=round(_sigmoid(mean - _Z80 * spread), 4),
                high=round(_sigmoid(mean + _Z80 * spread), 4),
            )
        )
    direction = "rising" if low > 1e-9 else "falling" if high < -1e-9 else "steady"
    return Forecast(
        available=True,
        horizon_days=horizon,
        p_now=round(p_now, 4),
        p_expected=path[-1].p,
        p_low=path[-1].low,
        p_high=path[-1].high,
        chance_above_line=round(float(norm.cdf((mean - _logit(line)) / spread)), 4),
        line=line,
        direction=direction,
        history=shown,
        path=path,
    )


def _feature(insight: Insight, name: str) -> float | None:
    for c in insight.feature_contributions:
        if c.feature in (name, f"f_{name}"):
            return c.value
    return None


def build_outlook(
    insight: Insight, history: Sequence[HypothesisSnapshot], *, sim_now: datetime, rules: Mapping[str, Any]
) -> RiskOutlook:
    """Score and forecast one insight from its latest daily snapshot and evidence."""
    cfg = settings_for(rules)
    forecast = forecast_confidence(history, sim_now=sim_now, cfg=cfg)
    seen = sorted((s for s in history if s.tick <= sim_now), key=lambda s: s.tick)
    likelihood = float(seen[-1].p_mid) if seen else insight.confidence.p_mid
    scored_on = (seen[-1].tick if seen else insight.timing.as_of).date().isoformat()

    weight = sum(e.weight for e in insight.evidence)
    severity = sum(e.severity * e.weight for e in insight.evidence) / weight if weight > 0 else 0.0
    processes = len((insight.exposure or {}).get("critical_processes", []))
    parts = {
        "observed": _clip01(_feature(insight, "impact") or 0.0),
        "severity": _clip01(severity),
        "processes": _clip01(processes / max(1, cfg["process_cap"])),
    }
    novel = insight.kind == InsightKind.NOVEL_PATTERN
    ctrl = None if novel else _feature(insight, "ctrl")
    control_known = ctrl is not None
    control_weakness = float(ctrl) if ctrl is not None else float(cfg["unknown_control_weakness"])
    scored = risk_score(likelihood=likelihood, impact_parts=parts, control_weakness=control_weakness, cfg=cfg)

    week_ago = sim_now - timedelta(days=7)
    recent = sum(1 for e in insight.evidence if week_ago < e.available_at <= sim_now)
    expected = {
        "mean": float(recent),
        "low": float(poisson.ppf(0.1, recent)) if recent else 0.0,
        "high": float(poisson.ppf(0.9, recent)) if recent else 0.0,
    }

    drivers = [f"{likelihood:.0%} likelihood, from {len(insight.evidence)} related records."]
    if processes:
        drivers.append(f"{processes} business process{'es' if processes != 1 else ''} could be affected.")
    drivers.append(f"Average record severity is {severity:.0%} of the maximum.")
    if not control_known:
        drivers.append("No known control is mapped, so control strength is assumed to be average.")
    elif control_weakness >= 0.6:
        drivers.append("The controls meant to stop this are failing or weak.")
    elif control_weakness > 0.2:
        drivers.append("Controls are only partly working.")
    else:
        drivers.append("Controls show no weakness, which lowers the score.")
    if novel:
        drivers.append("Unmapped pattern: likelihood is how tightly the records cluster, not a proven probability.")

    return RiskOutlook(
        insight_id=insight.insight_id,
        hypothesis_id=insight.hypothesis_id,
        state=str(insight.state),
        scored_on=scored_on,
        likelihood=round(likelihood, 4),
        impact_parts={k: round(v, 4) for k, v in parts.items()},
        control_weakness=round(control_weakness, 4),
        control_known=control_known,
        records_last_week=recent,
        expected_records=expected,
        drivers=drivers,
        forecast=forecast,
        **scored,
    )


def build_outlooks(
    insights: Sequence[Insight],
    histories: Mapping[str, Sequence[HypothesisSnapshot]],
    *,
    sim_now: datetime,
    rules: Mapping[str, Any],
) -> dict[str, Any]:
    """All outlooks, highest score first (deterministic tie-break on insight id)."""
    cfg = settings_for(rules)
    items = [build_outlook(i, histories.get(i.hypothesis_id, []), sim_now=sim_now, rules=rules) for i in insights]
    items.sort(key=lambda o: (-o.score, o.insight_id))
    return {
        "as_of": serialize_utc(sim_now),
        "horizon_days": cfg["horizon_days"],
        "line": cfg["line"],
        "rating_floors": cfg["rating"],
        "method": "Score = likelihood x impact, reduced when controls work. Forecast = damped robust trend of the daily score.",
        "items": [o.model_dump(mode="json") for o in items],
    }


def track_record(
    histories: Mapping[str, Sequence[HypothesisSnapshot]], *, sim_now: datetime, rules: Mapping[str, Any]
) -> dict[str, Any]:
    """Replay every past forecast against what happened, next to a "nothing changes" baseline.

    Each forecast sees only snapshots up to its own day. Only days where the hypothesis was already at or above the
    watch threshold are counted, so quiet hypotheses cannot flatter the result.
    """
    cfg = settings_for(rules)
    horizon, line = timedelta(days=cfg["horizon_days"]), cfg["line"]
    model_err: list[float] = []
    naive_err: list[float] = []
    model_brier: list[float] = []
    naive_brier: list[float] = []
    for hyp_id in sorted(histories):
        seen = sorted((s for s in histories[hyp_id] if s.tick <= sim_now), key=lambda s: s.tick)
        by_day = {s.tick.date(): s for s in seen}
        for i, snap in enumerate(seen):
            later = by_day.get((snap.tick + horizon).date())
            if later is None or snap.p_mid < cfg["watch"]:
                continue
            fc = forecast_confidence(seen[: i + 1], sim_now=snap.tick, cfg=cfg)
            if not fc.available:
                continue
            happened = 1.0 if later.p_mid >= line else 0.0
            model_err.append(abs(fc.p_expected - later.p_mid))
            naive_err.append(abs(snap.p_mid - later.p_mid))
            model_brier.append((fc.chance_above_line - happened) ** 2)
            naive_brier.append(((1.0 if snap.p_mid >= line else 0.0) - happened) ** 2)

    def mean(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 4) if xs else None

    return {
        "forecasts_checked": len(model_err),
        "horizon_days": cfg["horizon_days"],
        "model": {"average_miss": mean(model_err), "brier": mean(model_brier)},
        "no_change_baseline": {"average_miss": mean(naive_err), "brier": mean(naive_brier)},
        "note": "Measured on this synthetic replay only. It is not evidence of accuracy on real data.",
    }
