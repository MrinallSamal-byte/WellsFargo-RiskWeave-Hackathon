"""Evaluation package exports (ONLY authorized reader of code/data/evaluation)."""

from riskweave.evaluation.baselines import run_baselines
from riskweave.evaluation.harness import (
    EvaluationResult,
    ScenarioVerdict,
    evaluate_replay,
    load_expected_outcomes,
)
from riskweave.evaluation.report import render_evaluation_markdown, save_evaluation_artifacts

__all__ = [
    "EvaluationResult",
    "ScenarioVerdict",
    "evaluate_replay",
    "load_expected_outcomes",
    "render_evaluation_markdown",
    "run_baselines",
    "save_evaluation_artifacts",
]
