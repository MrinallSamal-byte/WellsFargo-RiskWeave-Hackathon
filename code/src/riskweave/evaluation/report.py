"""Markdown and JSON evaluation report writer (PLAN.md §26.4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from riskweave.evaluation.harness import EvaluationResult


def render_evaluation_markdown(res: EvaluationResult, baselines: list[dict[str, Any]] | None = None) -> str:
    lines = [
        "# RiskWeave Evaluation Report",
        "",
        "## Summary Metrics",
        "",
        f"- **Scenarios Passed:** {res.metrics.get('scenarios_passed')} / {res.metrics.get('scenarios_total')} ({res.metrics.get('detection_rate', 0)*100:.1f}%)",
        f"- **False Alerts (EMERGING or NEEDS_INVESTIGATION):** {res.metrics.get('false_alerts')}",
        f"- **Novel Patterns Raised:** {res.metrics.get('novel_patterns_raised')}, of which {res.metrics.get('novel_patterns_off_story')} are never mostly a planted novel story. Novel patterns are not counted as false alerts.",
        f"- **Mean Lead Time (days):** {res.metrics.get('mean_lead_time_days')}",
        f"- **Still EMERGING on the last day replayed:** {res.metrics.get('emerging_insights_total')}",
        f"- **Audit Hash Chain Valid:** `{res.audit_valid}`",
        f"- **Determinism Hash:** `{res.determinism_hash}`",
        "",
        "## Expected Outcomes vs Actual Results",
        "",
        "| Scenario | Outcome | Expected | Actual State | Window | Became Significant | Lead Time (d) | Verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for v in res.verdicts:
        win = f"{v.window_start or '-'} .. {v.window_end or '-'}"
        lines.append(
            f"| {v.scenario_id} ({v.priority}) | {v.outcome_type} | {v.expected} | {v.actual_state} | {win} | {v.became_significant_at or '-'} | {v.lead_time_days if v.lead_time_days is not None else '-'} | **{v.verdict}** |"
        )

    if res.non_alert_checks:
        lines.extend(["", "## Noise & False-Lead Checks (NL-1 .. NL-7)", "", "| Check | Status | Detail |", "|---|---|---|"])
        for c in res.non_alert_checks:
            lines.append(f"| {c['id']} | {'PASS' if c['ok'] else 'FAIL'} | {c['detail']} |")

    if baselines:
        ids = [v.scenario_id for v in res.verdicts]
        lines.extend(
            [
                "",
                "## Comparison Against Simple Baselines",
                "",
                "| Approach | " + " | ".join(ids) + " | Passed | Alerting system-days |",
                "|---|" + "---|" * (len(ids) + 2),
                "| RiskWeave | " + " | ".join(v.verdict for v in res.verdicts)
                + f" | {res.metrics.get('scenarios_passed')}/{res.metrics.get('scenarios_total')} | - |",
            ]
        )
        for b in baselines:
            lines.append(
                "| " + b["baseline"].replace("|", "\\|") + " | " + " | ".join(b["verdicts"].get(i, "-") for i in ids)
                + f" | {b.get('passed', '-')}/{len(ids)} | {b.get('alerting_system_days', '-')} |"
            )
        lines.extend(
            [
                "",
                "Every baseline verdict is computed from that rule's own alerts. An alert counts for a scenario when it points at "
                "one of the scenario's expected systems or failure modes. A threshold rule has no \"needs investigation\" "
                "answer, so it cannot pass the ambiguous scenario. For the novel scenario a baseline only has to point at an affected system, "
                "which is easier than the rule RiskWeave must meet. The baselines are untuned.",
            ]
        )

    lines.extend(
        [
            "",
            "## Known Limitations",
            "",
            "- The novel scenario passes when a pattern is first made mostly (half or more) of the records planted for that story. Other novel patterns are not counted as false alerts.",
            "- Synthetic evaluation dataset reflects Meridian Digital Bank assumptions; production calibration requires historical backtesting via `scripts/calibrate.py` or RW-10 governed proposals.",
            "- Default configuration uses offline TF-IDF + domain lexicon (`LLM_PROVIDER=none`) so narratives are deterministic template summaries unless an external or local Ollama model is explicitly enabled.",
            "- Demo-grade header identity (`X-Actor` / `X-Role`) is documented for hackathon demonstration; production deployment requires enterprise SSO/OIDC and RBAC.",
            "- No scenario plants a true card-not-present fraud, defective-release or DDoS risk. Only the look-alike non-alert checks (NL-3, NL-5, NL-6) exercise those three failure modes, so their detection is untested.",
            "- The synthetic data has no transaction or authorisation aggregates by channel or region, which `Challenge_Overview.md` §5 suggests.",
            "- Telemetry carries a single timestamp, so a reading is treated as known the moment it is measured. `Challenge_Overview.md` §5 asks for separate event and observed timestamps; late-arriving telemetry is not modelled.",
            "- Business events, controls, control tests, security alerts and failure modes are fewer than the approximate sizes suggested in `Challenge_Overview.md` §5 (counts in `docs/UNDERSTAND.md` §13).",
        ]
    )
    return "\n".join(lines) + "\n"


def save_evaluation_artifacts(
    res: EvaluationResult,
    out_dir: str | Path,
    baselines: list[dict[str, Any]] | None = None,
) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / "evaluation_report.md"
    json_path = out / "evaluation_results.json"
    md_path.write_text(render_evaluation_markdown(res, baselines=baselines), encoding="utf-8")
    payload = {
        "metrics": res.metrics,
        "determinism_hash": res.determinism_hash,
        "audit_valid": res.audit_valid,
        "verdicts": [v.__dict__ for v in res.verdicts],
        "non_alert_checks": res.non_alert_checks,
        "baselines": baselines or [],
        "p_curves": res.p_curves,
    }
    json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return md_path, json_path
