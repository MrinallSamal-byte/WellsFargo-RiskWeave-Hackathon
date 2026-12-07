# 7. Explanations and advice

[Index](README.md) · [Next: review and audit](08-review-and-audit.md)

Code: `code/src/riskweave/explain/`, `llm/`, `detection/forecast.py`, `detection/control_advisor.py`.

## The insight

A hypothesis at Watch or higher gets an **insight**: the full case for one risk. A new version is saved when its state
changes, its score moves by 0.05 or more, a new record joins, a dismissed risk returns, or late data changes the past.
Earlier versions stay readable.

It holds: title, state, review status, risk type, affected systems, low, likely and high confidence, key dates, patterns
over time, each factor's contribution, the six safety checks, supporting records with their weights, counter-evidence,
reasons for doubt, open questions, suggested next steps, graph paths, a written summary, the configuration hash and a
"decision support only" notice.

| Part | What it is |
|---|---|
| Timeline | Score over time with its low–high band and state changes |
| Sensitivity | How the score changes when each record is left out |
| Evidence pack | HTML, ZIP (with SHA-256 checksums) or JSON download |

## The written summary

By default a **template** writes it from the insight's own figures and cites record IDs.

A language model can rewrite it only when someone presses "Regenerate" **and** `LLM_PROVIDER` is set **and**
`LLM_SEND_ALLOWED=true` (Anthropic, OpenAI-compatible or a local Ollama). Record text is cleaned and wrapped so it
cannot act as instructions. The reply is rejected, and the template used, if it cites a record that is not there, states
a number that is not in the insight, or uses decision wording. The model never changes a score or state. See
[AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md](../AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md).

## Advisory features

**None of these affects detection, safety checks or states.**

### Risk score (0 to 100)

- Impact = 35% observed harm (the impact factor) + 35% average record severity + 30% business processes affected (4 or more is full).
- Before controls = 100 × likelihood × impact.
- Score = that × `(1 − 0.4 × (1 − control weakness))`; working controls reduce it by up to 40%. Unknown weakness counts as 0.5.
- Rating: 60+ Critical (P1), 40+ High (P2), 20+ Medium (P3), otherwise Low (P4).

### 7-day forecast

A damped trend (Theil–Sen on the score's log-odds) with an 80% band, from the risk's own recent daily scores, using
nothing from the future. None is made when there is too little history or the risk has not been re-scored for over
2 days. The app also compares past forecasts with what then happened. That measures this replay only.

A second, simpler extrapolation estimates in how many days a Watch or Needs-investigation risk could reach the line.

### Blast radius

Which applications, business processes, owners and controls depend on the affected systems, weighted by criticality.

### Control tests to run

| Reason | Meaning | Priority |
|---|---|---|
| Implicated by evidence | A record points at this control | High |
| Partial result | Last test partly effective or ineffective | High |
| Stale test | Passed before the latest signals began | High |
| Overdue | No test within twice its normal interval, or never | Medium |

The Controls screen also flags a control that passes while harm on its systems has doubled.

### Playbooks

Each risk theme has an owner, response times, actions and an escalation ladder in `code/config/action_plans.yaml`. Times
are displayed, not enforced.

## The in-app assistant

"Ask a question" answers a fixed set of questions by assembling what is already on screen. It does not use a language
model.
