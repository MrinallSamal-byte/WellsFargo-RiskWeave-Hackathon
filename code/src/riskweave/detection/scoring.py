"""Pure additive log-odds scoring function (PLAN.md §13.5, AGENTS.md §5)."""

from __future__ import annotations

import math
from typing import Any

from riskweave.models.detection import FeatureContribution, ScoreResult

FEATURE_ORDER = (
    ("f_acc", "acc", 1.0),
    ("f_div", "div", 1.0),
    ("f_indep", "indep", 1.0),
    ("f_pers", "pers", 1.0),
    ("f_trend", "trend", 1.0),
    ("f_ctrl", "ctrl", 1.0),
    ("f_spread", "spread", 1.0),
    ("f_impact", "impact", 1.0),
    ("f_counter", "counter", -1.0),
)


def sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def score(
    features: dict[str, float],
    rules: dict[str, Any],
    *,
    fm_id: str | None = None,
    bias_override: float | None = None,
) -> ScoreResult:
    """Compute additive log-odds score and per-feature contributions summing exactly to logit."""
    w_cfg = rules.get("weights", {})
    bias = float(bias_override if bias_override is not None else w_cfg.get("bias", -4.0))

    priors = rules.get("prior_base_rates", {})
    default_prior = float(priors.get("default", 0.05))
    fm_prior = float(priors.get(fm_id, default_prior)) if fm_id else default_prior
    prior_adj = math.log(max(fm_prior, 1e-6) / max(default_prior, 1e-6))

    contributions: list[FeatureContribution] = [
        FeatureContribution(feature="bias", value=1.0, beta=bias, contribution=round(bias, 6))
    ]
    logit = bias

    for f_key, w_key, sign in FEATURE_ORDER:
        f_val = float(features.get(f_key, 0.0))
        beta = float(w_cfg.get(w_key, 0.0))
        contrib = sign * beta * f_val
        logit += contrib
        contributions.append(
            FeatureContribution(
                feature=f_key,
                value=round(f_val, 4),
                beta=round(sign * beta, 4),
                contribution=round(contrib, 6),
            )
        )

    if abs(prior_adj) > 1e-9:
        logit += prior_adj
        contributions.append(
            FeatureContribution(feature="prior_adj", value=1.0, beta=round(prior_adj, 4), contribution=round(prior_adj, 6))
        )

    p_mid = sigmoid(logit)
    return ScoreResult(
        logit=round(logit, 6),
        p_mid=round(p_mid, 6),
        features=dict(features),
        contributions=contributions,
        prior_adj=round(prior_adj, 6),
    )
