"""Explanatory scenario signature matcher (PLAN.md §13.10; never enters logit)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import yaml

from riskweave.models.insight import ScenarioMatch
from riskweave.models.records import Signal


def load_scenario_library(config_dir: str | Path) -> list[dict[str, Any]]:
    path = Path(config_dir) / "scenario_library.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("signatures", []))


def _lcs_len(seq_types: Sequence[str], sig_steps: Sequence[Sequence[str]]) -> int:
    m, n = len(seq_types), len(sig_steps)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if seq_types[i - 1] in sig_steps[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[m][n]


def match_scenario_signature(
    signals: Sequence[Signal],
    library: Sequence[dict[str, Any]],
) -> ScenarioMatch | None:
    """Compute best explanatory signature match = 0.5*jaccard + 0.5*norm_lcs."""
    if not signals or not library:
        return None
    ordered = sorted(signals, key=lambda s: (s.event_time, s.signal_id))
    # Deduplicate consecutive identical source types for clean sequence matching
    type_seq: list[str] = []
    for s in ordered:
        st = str(s.source_type)
        if not type_seq or type_seq[-1] != st:
            type_seq.append(st)
    obs_set = set(type_seq)

    best_name: str | None = None
    best_score = 0.0
    for sig in library:
        name = str(sig.get("name", ""))
        steps = [[str(x) for x in grp] for grp in sig.get("sequence", [])]
        if not steps:
            continue
        sig_flat = {t for grp in steps for t in grp}
        union = obs_set | sig_flat
        jac = len(obs_set & sig_flat) / len(union) if union else 0.0
        lcs = _lcs_len(type_seq, steps) / float(len(steps))
        score = 0.5 * jac + 0.5 * lcs
        if score > best_score:
            best_score = score
            best_name = name

    if best_name is None or best_score < 0.30:
        return None
    return ScenarioMatch(pattern=best_name, score=round(best_score, 4))
