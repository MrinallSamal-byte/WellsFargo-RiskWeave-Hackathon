# RiskWeave Evaluation Report

## Summary Metrics

- **Scenarios Passed:** 5 / 5 (100.0%)
- **False Alerts (EMERGING or NEEDS_INVESTIGATION):** 0
- **Novel Patterns Raised:** 3, of which 2 are never mostly a planted novel story. Novel patterns are not counted as false alerts.
- **Mean Lead Time (days):** 5.5
- **Still EMERGING on the last day replayed:** 0
- **Audit Hash Chain Valid:** `True`
- **Determinism Hash:** `7715020e3e178048ef9d42fa827895bf0fb35d2c63d207cc77d85289fb3a924d`

## Expected Outcomes vs Actual Results

| Scenario | Outcome | Expected | Actual State | Window | Became Significant | Lead Time (d) | Verdict |
|---|---|---|---|---|---|---|---|
| SCN-1 (P0) | TRUE_EMERGENCE | FM-ATO:EMERGING | EMERGING | 2026-10-17 .. 2026-10-23 | 2026-10-18 | 7.0 | **HIT** |
| SCN-2 (P1) | TRUE_EMERGENCE | FM-CAP:EMERGING | EMERGING | 2026-10-28 .. 2026-10-31 | 2026-10-28 | 4.0 | **HIT** |
| SCN-3 (P0) | NO_EMERGENCE | NO_ALERT | NONE/WATCH | 2026-10-14 .. 2026-10-20 | - | - | **CORRECT_NO_ALERT** |
| SCN-4 (P0) | AMBIGUOUS | FM-TPV:NEEDS_INVESTIGATION | NEEDS_INVESTIGATION | 2026-10-13 .. 2026-10-22 | 2026-10-18 | - | **CORRECT_AMBIGUOUS** |
| SCN-5 (P1) | NOVEL | NOVEL_CANDIDATE | NOVEL_CANDIDATE | 2026-10-28 .. 2026-11-05 | 2026-11-05 | - | **HIT** |

## Noise & False-Lead Checks (NL-1 .. NL-7)

| Check | Status | Detail |
|---|---|---|
| NL-1 | PASS | No alert |
| NL-2 | PASS | No alert |
| NL-3 | PASS | No alert |
| NL-4 | PASS | No alert |
| NL-5 | PASS | No alert |
| NL-6 | PASS | No alert |
| NL-7 | PASS | Feed silence tested |

## Comparison Against Simple Baselines

| Approach | SCN-1 | SCN-2 | SCN-3 | SCN-4 | SCN-5 | Passed | Alerting system-days |
|---|---|---|---|---|---|---|---|
| RiskWeave | HIT | HIT | CORRECT_NO_ALERT | CORRECT_AMBIGUOUS | HIT | 5/5 | - |
| B1: Any KRI Red | LATE | LATE | CORRECT_NO_ALERT | MISS | MISS | 1/5 | 3 |
| B2: Any Telemetry \|z\| > 3 | EARLY | EARLY | FALSE_ALERT | EARLY | EARLY | 0/5 | 305 |
| B3: 7d Incidents+Issues >= 3 | EARLY | HIT | CORRECT_NO_ALERT | MISS | EARLY | 2/5 | 7 |

Every baseline verdict is computed from that rule's own alerts. An alert counts for a scenario when it points at one of the scenario's expected systems or failure modes. A threshold rule has no "needs investigation" answer, so it cannot pass the ambiguous scenario. For the novel scenario a baseline only has to point at an affected system, which is easier than the rule RiskWeave must meet. The baselines are untuned.

## Known Limitations

- The novel scenario passes when a pattern is first made mostly (half or more) of the records planted for that story. Other novel patterns are not counted as false alerts.
- Synthetic evaluation dataset reflects Meridian Digital Bank assumptions; production calibration requires historical backtesting via `scripts/calibrate.py` or RW-10 governed proposals.
- Default configuration uses offline TF-IDF + domain lexicon (`LLM_PROVIDER=none`) so narratives are deterministic template summaries unless an external or local Ollama model is explicitly enabled.
- Demo-grade header identity (`X-Actor` / `X-Role`) is documented for hackathon demonstration; production deployment requires enterprise SSO/OIDC and RBAC.
- No scenario plants a true card-not-present fraud, defective-release or DDoS risk. Only the look-alike non-alert checks (NL-3, NL-5, NL-6) exercise those three failure modes, so their detection is untested.
- The synthetic data has no transaction or authorisation aggregates by channel or region, which `Challenge_Overview.md` §5 suggests.
- Telemetry carries a single timestamp, so a reading is treated as known the moment it is measured. `Challenge_Overview.md` §5 asks for separate event and observed timestamps; late-arriving telemetry is not modelled.
- Business events, controls, control tests, security alerts and failure modes are fewer than the approximate sizes suggested in `Challenge_Overview.md` §5 (counts in `docs/UNDERSTAND.md` §13).
