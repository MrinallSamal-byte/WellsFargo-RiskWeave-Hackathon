# RiskWeave Demo Walkthrough (`3:00–3:30`)

- **Video Link:** Pending upload (run the walkthrough live below on `http://localhost:8080`)
- **Recommended Capture Resolution:** `1366x768` or `1920x1080`
- **Startup Mode:** Default `AUTO_RUN_TO=2026-10-16T00:00:00Z` (Day 46, dataset version A), `LLM_PROVIDER=none`

## Segment Guide
1. **0:00–0:20 — Problem & today's queue (D46):** Risk Radar at `2026-10-16`: weak account-takeover signals are building since D36, nothing has crossed yet. Show the **risk register** (status, score, 7-day outlook), expand a row for the hypothesis (statement, expected vs observed evidence), and point to the data-gap line.
2. **0:20–1:05 — True emergence (`SCN-1` / `FM-ATO`):** Press `+1d` until `2026-10-18`: `FM-ATO` turns *Emerging* 7 days before the customer loss. Open it: header figures, **Evidence over time**, **Risk score and forecast** (advice only), then the **Why now?** tab: building for 12+ days, change this week, strongest recent evidence, benign explanations weighed, and why not the competing hypotheses.
3. **1:05–1:50 — Explainability & action:** Timeline with pessimistic/optimistic band, Evidence (impact if removed, challenge), Why it fired (gates G1–G6), knowledge-graph path, blast radius and control tests, then the **Action plan** tab (External Fraud playbook, owner, SLA) and the evidence-pack export. Record a review decision (note required; confirm needs a reviewer).
4. **1:50–2:15 — Restraint on the benign decoy (`SCN-3`, D44–D50):** The festive cashback campaign overlaps the build-up but raises no alert of its own (`EXPLAINED_BY` dampening).
5. **2:15–2:40 — Ambiguity (`SCN-4` / `FM-TPV`):** *Needs investigation*: wide confidence range, late incident, telemetry gap, contradicting vendor notice, stale control test.
6. **2:40–2:55 — Capacity and novel pattern (`SCN-2`, `SCN-5`):** `+7d` to `2026-10-30`: capacity exhaustion emerged on `2026-10-28`. `+7d` again to `2026-11-06`: open the *Novel pattern* on the **ledger** (`APP-LDG`, raised `2026-11-05`); that is the duplicate debits. Say openly that the other novel patterns on screen are not the planted one. Use **Ask a question** → "what needs action today?".
7. **2:55–3:20 — Governance & evaluation:** Human oversight (thresholds, SLAs, roles, what-if), audit hash chain verified, Evaluation page, and `artifacts/test-results/versions_report.md`: versions B–E with unchanged rules (D null: nothing reached investigation).
