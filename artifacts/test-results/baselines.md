# Baseline Comparison Report

| System | SCN-1 | SCN-2 | SCN-3 | SCN-4 | SCN-5 | Passed | Alerting system-days |
|---|---|---|---|---|---|---|---|
| **RiskWeave** | HIT | HIT | CORRECT_NO_ALERT | CORRECT_AMBIGUOUS | HIT | **5/5** | - |
| B1: Any KRI Red | LATE | LATE | CORRECT_NO_ALERT | MISS | MISS | 1/5 | 3 |
| B2: Any Telemetry \|z\| > 3 | EARLY | EARLY | FALSE_ALERT | EARLY | EARLY | 0/5 | 305 |
| B3: 7d Incidents+Issues >= 3 | EARLY | HIT | CORRECT_NO_ALERT | MISS | EARLY | 2/5 | 7 |

How verdicts are decided (`code/src/riskweave/evaluation/baselines.py`): each baseline is one threshold rule, and
every verdict is computed from its own alerts. An alert counts for a scenario when it points at one of the
scenario's expected systems or failure modes. For true and novel emergence the first such alert inside the window
is a HIT, earlier is EARLY, later is LATE. A threshold rule cannot answer "needs investigation", so an alert on
the ambiguous scenario is OVERCONFIDENT. For the novel scenario a baseline only has to point at an affected system,
which is easier than the rule RiskWeave must meet (a pattern made mostly of the planted records). The rules are untuned.
