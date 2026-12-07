# RiskWeave: what is implemented

This document lists what is built, where it lives, how it is tested, and what is not built or not right. It describes the
code as it stood on 5 December 2026. For the overview and setup steps see the [README](../README.md).

Paths are relative to `code/src/riskweave/` unless they start with `code/`, `artifacts/` or `docs/`.

## Contents

1. [Official requirements](#1-official-requirements)
2. [Data generation](#2-data-generation)
3. [Daily processing](#3-daily-processing)
4. [Ingestion](#4-ingestion)
5. [Temporal analytics](#5-temporal-analytics)
6. [Text matching and knowledge graph](#6-text-matching-and-knowledge-graph)
7. [Detection](#7-detection)
8. [Explanation](#8-explanation)
9. [Advisory features](#9-advisory-features)
10. [Human review and audit](#10-human-review-and-audit)
11. [Evaluation](#11-evaluation)
12. [API](#12-api)
13. [Web application](#13-web-application)
14. [Configuration, deployment and tools](#14-configuration-deployment-and-tools)
15. [Tests](#15-tests)
16. [Not implemented](#16-not-implemented)
17. [Known defects and limits](#17-known-defects-and-limits)

## 1. Official requirements

**Met** means the behaviour exists and an automated test exercises it. **Partly** means it works with a stated limit.

### Expected outcomes

| Outcome | Status | Planted story | Test |
|---|---|---|---|
| True temporal emergence | Met | Account takeover (SCN-1), gateway capacity (SCN-2) | `T_ACC_01`, `T_ACC_02` |
| No material emergence | Met for `EMERGING` and `NEEDS_INVESTIGATION`; see [section 17](#17-known-defects-and-limits) on novel patterns | Cashback campaign (SCN-3), seven false leads | `T_ACC_03`, `T_ACC_06_07` |
| Ambiguous emergence | Met | Card token vendor (SCN-4) | `T_ACC_04` |
| Novel pattern discovery | Partly: finds the planted pattern late in its window, and raises other novel patterns | Duplicate debits (SCN-5) | `T_ACC_05` |

### Core requirements

| No. | Requirement | Status | Where |
|---|---|---|---|
| 5 | Ingest timestamped records over a configurable simulated timeline | Met | `ingest/`, `sim/`; `SIM_START`, `SIM_END`, `SIM_STEP` |
| 6 | At least three artefact types | Met: 11 record types plus 2 derived types | `ingest/`, `temporal/` |
| 7 | Build and keep updating a knowledge graph | Met | `graph/` |
| 8 | Semantic matching, graph reasoning and temporal analysis | Met | `semantic/`, `graph/`, `temporal/` |
| 9 | Accumulation, persistence, increasing frequency or severity | Met | `detection/features.py`, `temporal/trend.py` |
| 10 | Insight with failure mode and affected entities | Met | `explain/insight_builder.py` |
| 11 | Identify within an acceptable detection window | Met on version A; see the version results in [section 11](#11-evaluation) | `detection/` |
| 12 | No insight when similar signals do not form a pattern | Partly: no false `EMERGING` or `NEEDS_INVESTIGATION`; unrelated novel patterns do appear | `detection/gates.py` |
| 13 | Explainable timeline and graph path | Met | `explain/timeline.py`, `graph/paths.py` |
| 14 | Audit trail of records, graph changes, reasoning and reviewer actions | Met | `audit/` |

## 2. Data generation

All data is synthetic and describes the fictional Meridian Digital Bank.
[Diagram](../artifacts/arch/data-generation.png).

| Part | What it does | Where |
|---|---|---|
| Reference data | 11 applications, 6 processes, 4 vendors, 7 teams, 9 controls, 7 KRIs, 5 risk themes, 6 failure modes and their links (12 files) | `code/src/datagen/reference.py` |
| Normal activity | Hourly telemetry with daily and weekly rhythm, background incidents, defects, changes, alerts, complaints | `code/src/datagen/baseline.py` |
| Five stories | Two real risks, one decoy, one ambiguous, one novel | `code/src/datagen/scenarios/` |
| False leads | NL-1 to NL-7 | `code/src/datagen/noise.py` |
| Writer | CSV files and a separate answer sheet | `code/src/datagen/writer.py` |
| Checker | 9 checks, run on request | `code/src/datagen/validate_data.py` |
| Five versions | A main, B reseed, C shifted, D null, E hard | `code/scripts/generate_datasets.py` |

Version A has about 113,900 rows over 90 days (2026-09-01 to 2026-11-29). The same seed and settings write the same
files byte for byte (checked for version A).

## 3. Daily processing

One tick is one simulated day. `pipeline.py` runs these in order:

1. Release the records reported by that day.
2. Ingest them, one source type at a time in sorted order.
3. Update temporal analytics.
4. Update the knowledge graph.
5. Score hypotheses, apply state changes, look for novel patterns.
6. Build new versions of the insights that changed.
7. Write the audit entry and push a live update to the browser.

`sim/clock.py` and `sim/runner.py` provide step, run to a date, play, pause and reset under a lock, with each tick in one
database transaction. Pipeline logic uses simulated time. A determinism hash confirms that two runs match
(`runtime.py`, test `T_SIM_03`).

## 4. Ingestion

| Feature | Detail | Where |
|---|---|---|
| Field mapping | Driven by `code/config/source_mappings.yaml` and `severity_maps.yaml` | `ingest/mapper.py` |
| Masking | Email, US-format phone, IBAN, card numbers passing the Luhn check, IPv4 outside documentation ranges | `ingest/pii.py` |
| Validation | Bad records are quarantined with a reason; softer problems become quality flags | `ingest/validator.py` |
| Duplicates and versions | Exact repeats ignored, newer versions replace older, retractions carry no weight, near-identical complaints counted once | `ingest/dedupe.py` |
| Late arrivals | Flagged when reported more than 48 hours after the event | `ingest/service.py` |
| No look-ahead | A record is visible only when `available_at <= sim_now`. Telemetry has one timestamp | `ingest/loader.py` |
| Telemetry | Separate vectorised path; any ISO-8601 time spelling; a declared unit is trusted | `ingest/service.py` |
| Messy files | Byte-order marks and extra columns are accepted; rows with spilled cells are set aside | `ingest/loader.py`, `ingest/service.py` |
| Failure isolation | A record that raises is quarantined as `PROCESSING_ERROR`; the batch and the replay continue | `ingest/service.py` |
| Resends | A repeated broken row changes nothing; a corrected resend of a quarantined record is accepted | `db/repositories`, `ingest/service.py` |
| Adding records | `POST /api/ingest/records` and `/api/ingest/upload` link at once, score at the next tick, and run under the replay lock | `pipeline.py`, `sim/runner.py` |

Tests: `T_ING_01` to `T_ING_07`, `T_RW_IN_01` to `T_RW_IN_09`, `T_SIM_01_02`.

## 5. Temporal analytics

| Feature | Detail | Where |
|---|---|---|
| Baseline | Median and MAD over the previous 14 days, aware of hour and day type | `temporal/baseline.py` |
| Anomaly episodes | CUSUM and persistence rules; recovery and reopening counted as recurrence; isolated spikes marked | `temporal/cusum.py`, `temporal/episodes.py` |
| Bursts | Poisson test on daily alert and complaint counts | `temporal/bursts.py` |
| Gaps | Missing telemetry | `temporal/gaps.py` |
| Trends | Rate-ratio test, Mann–Kendall severity trend, persistence | `temporal/trend.py` |
| Feed health | Silent, degraded or healthy for each source | `temporal/data_health.py` |

`temporal/ewma.py` and the lead–lag function exist but the pipeline does not call them.
Tests: `T_TMP_01` to `T_TMP_08`.

## 6. Text matching and knowledge graph

**Text matching** (`semantic/`): TF-IDF cosine similarity, 60% words and 40% character groups, with a domain synonym list.
It is fitted on the taxonomy, control names, synonyms and a fixed corpus, never on the test records. Tests: `T_SEM_01`
to `T_SEM_04`.

**Graph store** (`graph/store.py`): versioned rows in SQLite plus a NetworkX multi-graph in memory; can be read as of
any day; readers get a frozen copy while the replay writes.

**Eight linkers** (`graph/linkers/`), in order:

| Linker | Adds |
|---|---|
| Explicit | Links from IDs written in the record |
| Entity inference | Systems and processes implied by the text or the reference data |
| Semantic | Likely failure mode and related records |
| Graph path | Relevance along dependencies, combined with the other evidence |
| Temporal | What preceded what; changes that may have introduced harm |
| Explained by | Campaigns, holidays or maintenance that account for a spike |
| Contradiction | Evidence that argues the other way |
| Remediation | Fixes that match earlier defects |

**Queries and export:** supporting and opposing signals, best paths, evidence sub-graph (`graph/reasoning.py`,
`graph/paths.py`); export as JSON, GraphML or Cypher (`graph/export.py`).
Tests: `T_KG_01` to `T_KG_08`, two concurrency tests.

## 7. Detection

| Step | Detail | Where |
|---|---|---|
| Grouping | Evidence for one failure mode over connected systems; IDs stay stable as groups grow | `detection/hypotheses.py` |
| Evidence weight | Severity × link strength × source reliability × age decay; reduced when explained (×0.2), disputed or isolated | `detection/evidence.py` |
| Factors | Accumulation, diversity, independence, persistence, trend, control weakness, spread, impact, and counter-evidence | `detection/features.py` |
| Score | Additive log-odds. Bias −4.3; weights 2.8, 1.2, 0.4, 0.9, 1.6, 1.1, 0.4, 1.4; counter −2.0 | `detection/scoring.py` |
| Uncertainty | Low and high estimates, 80% interval, open questions | `detection/uncertainty.py` |
| Safety checks | G1 3+ items, G2 3+ source types, G3 3+ days, G4 no item over 60%, G5 counter-evidence below 0.6, G6 a record beyond telemetry | `detection/gates.py` |
| States | `NONE`, `WATCH`, `EMERGING`, `NEEDS_INVESTIGATION`, `RESOLVING`, `CLOSED`, with hysteresis | `detection/state_machine.py` |
| Dismissal | Muted until the score rises 0.15 and at least 2 new items arrive | `detection/state_machine.py` |
| Novel patterns | Louvain clustering of unexplained signals: 4+ items, 3+ types, 3+ days, stable for 3 days | `detection/novel.py` |
| Signature match | A descriptive label only; it never enters the score | `detection/scenario_match.py` |

Key thresholds (`code/config/rules.yaml`): emerge 0.74 on the low estimate, watch 0.30, downgrade below 0.50 for 3 days,
look-back 21 days. Tests: `T_DET_01` to `T_DET_07`, `T_ACC_01` to `T_ACC_07`.

## 8. Explanation

Each raised risk becomes a versioned **insight** (`explain/insight_builder.py`) holding: title, state, review status,
failure mode, affected entities, confidence range, timing, temporal patterns, factor contributions, safety checks,
evidence, counter-evidence, uncertainty reasons, open questions, next steps, graph paths, narrative, configuration hash
and a decision-support disclaimer.

| Feature | Detail | Where |
|---|---|---|
| Timeline | Records and score over time with low and high bands | `explain/timeline.py` |
| Sensitivity | Effect of removing each item | `explain/sensitivity.py` |
| Template narrative | Fixed wording that cites record IDs | `explain/narrative_template.py` |
| Optional model narrative | Used only on "regenerate"; needs `LLM_PROVIDER` and `LLM_SEND_ALLOWED=true` | `explain/narrative_llm.py`, `llm/` |
| Model safeguards | Record text is wrapped and cleaned; citations, numbers and decision wording are checked; template fallback | `llm/sanitize.py`, `explain/citation_validator.py` |
| Providers | Anthropic, OpenAI-compatible, Ollama, and an offline fake for tests | `llm/` |

Tests: `T_EXP_05`, `T_LLM_01` to `T_LLM_05`.

## 9. Advisory features

None of these changes detection, safety checks or states.

| ID | Feature | Where | Test |
|---|---|---|---|
| RW-01 | Blast radius: downstream applications, processes and controls | `graph/impact.py` | `T_RW_01a`, `T_RW_01b` |
| RW-02 | Trajectory: Theil–Sen extrapolation of the score | `detection/forecast.py` | `T_RW_02a`, `T_RW_02b_c` |
| RW-03 | Control tests to run and control coverage gaps | `detection/control_advisor.py` | `T_RW_03a` |
| RW-04 | Evidence pack as HTML, ZIP or JSON; the ZIP has a SHA-256 manifest | `explain/export.py` | `T_RW_04a_b_c` |
| RW-05 | Data health: silence, delay, gaps | `temporal/data_health.py` | `T_RW_05a_b_c` |
| — | Risk score (likelihood × impact, reduced for working controls), 7-day forecast and forecast track record | `explain/outlook.py` | `test_outlook.py` (5) |
| — | Playbooks: owner and actions per risk theme | `code/config/action_plans.yaml` | `test_action_plans_config.py` |
| — | Chart counts for the screens | `explain/analytics.py` | — |

## 10. Human review and audit

| Action | Analyst | Reviewer or admin | Needs a reason |
|---|:---:|:---:|:---:|
| Acknowledge, start investigation | Yes | Yes | No |
| Request information, add note | Yes | Yes | Yes |
| Challenge evidence (re-scores at once) | Yes | Yes | Yes |
| Escalate | Yes | Yes | Yes |
| Dismiss (also needs a reason code) | Yes | Yes | Yes |
| Approve escalation (not your own) | No | Yes | No |
| Confirm, reopen | No | Yes | Yes |
| Promote a pattern to the taxonomy (only records the request) | No | Yes | Yes |

Version locking rejects a decision made on an outdated insight (`review/service.py`, test `T_REV_01_02_03_04`).

**Audit** (`audit/`): an append-only SHA-256 hash chain; database triggers block update and delete; verification and
export endpoints. It records incoming records (quarantined, duplicate, re-versioned, masked), graph changes, scores,
state changes, insight versions, model calls, exports and reviewer actions. Tests: `T_AUD_01` to `T_AUD_03`.

**Identity** is demonstration only: the role comes from a request header. Setting `API_KEYS` requires a key instead.

## 11. Evaluation

`evaluation/` is the only package that reads `code/data/evaluation/`. A guard test enforces this.

A true emergence is a **hit** when the first `EMERGING` day for the expected failure mode falls inside the detection
window; the affected systems are not part of that verdict. The novel story is a hit when a novel pattern first has at
least half of its records planted for that story, inside the window. False alerts count `EMERGING` and
`NEEDS_INVESTIGATION` only; novel patterns are counted separately.

| Version | Passed | False alerts | Mean warning (days) | Novel patterns (not the planted one) | The miss |
|---|---:|---:|---:|---:|---|
| A main | 5/5 | 0 | 5.5 | 3 (2) | — |
| B reseed | 5/5 | 0 | 5.5 | 5 (4) | — |
| C shifted | 4/5 | 0 | 6.0 | 6 (5) | Capacity raised 2 days early |
| D null | 1/1 | 0 | — | 1 (1) | Nothing reached investigation |
| E hard | 5/5 | 0 | 5.0 | 4 (2) | — |

Also built: three untuned baselines whose verdicts are computed from their own alerts (1/5, 0/5 and 2/5 on version A),
a report writer, a three-seed robustness script, a test on unseen datasets
([`generalization.md`](../artifacts/test-results/generalization.md)) and the Evaluation screen. Published outputs are in
[`artifacts/test-results/`](../artifacts/test-results/).

## 12. API

All paths start with `/api` except `/health` and `/`. Reading needs no particular role.

| Group | Endpoints | Who can write |
|---|---|---|
| System | `/health`, `/meta`, `/config`, `/stream` | — |
| Simulation | `/sim/state`, `/sim/step`, `/sim/run`, `/sim/play`, `/sim/pause`, `/sim/reset` | Any role; reset needs admin |
| Ingestion | `/ingest/records`, `/ingest/upload`, `/ingest/quarantine` | Any role |
| Records | `/signals`, `/signals/{id}`, `/timeseries` | — |
| Graph | `/graph`, `/graph/path`, `/graph/stats`, `/graph/export`, `/entities`, `/entities/{id}`, `/entities/{id}/impact` | — |
| Controls and health | `/controls/assurance`, `/controls/health`, `/data-health` | — |
| Hypotheses | `/hypotheses`, `/hypotheses/{id}/history` | — |
| Insights | `/insights`, `/insights/{id}` and its `/versions`, `/timeline`, `/graph`, `/sensitivity`, `/llm-calls`, `/export` | — |
| Review | `/insights/{id}/actions` | Per the table in section 10 |
| Narrative | `/insights/{id}/narrative/regenerate` | Any role |
| Audit | `/audit`, `/audit/verify`, `/audit/export` | — |
| Analytics | `/risk/outlook`, `/risk/track-record`, `/analytics/overview` | — |
| Evaluation | `/eval/report`, `/eval/run` | `run` needs admin |

"Any role" means analyst, reviewer or admin. Interactive documentation is at `/docs`.

## 13. Web application

React, TypeScript, Vite, Tailwind, TanStack Query, Recharts and Cytoscape (`code/web/`).

| Screen | What it shows |
|---|---|
| Risk Radar | Insights ranked by urgency with score and outlook |
| Risk detail | Tabs: Why now?, Action plan, Timeline, Evidence, Why it fired, Graph, Impact & controls, Uncertainty, Activity |
| Signals | Records, telemetry, quarantine, and adding a record |
| Data Health | Feed silence, delay and late arrivals |
| Knowledge Graph | Entities, links, inspector and blast radius |
| Controls | Test results, age and coverage gaps |
| Playbooks | Owners and action plans per risk theme |
| Human oversight | Thresholds, safety checks, a preview of a different emergence threshold, response time limits, roles |
| Audit Trail | Entries with filters and chain verification |
| Evaluation | Verdicts, baselines and forecast accuracy |
| How it works | Method, safeguards and running configuration |

Also: replay controls, an as-of day slider on the Knowledge Graph, a role switcher, live updates, a command search (Ctrl/Cmd+K or `/`; `.` adds a
day, `>` adds seven) and a question assistant that answers from the app's own data without a language model.

There are no automated interface tests. The build runs a type check.

## 14. Configuration, deployment and tools

| File in `code/config/` | Holds |
|---|---|
| `rules.yaml` | Windows, weights, thresholds, safety checks, temporal and novel settings, feature flags |
| `taxonomy.yaml` | Risk themes and failure modes |
| `lexicon.yaml`, `semantic_corpus.txt` | Synonyms and the fixed text corpus |
| `source_mappings.yaml`, `severity_maps.yaml` | How each source is read |
| `scenario_library.yaml` | Descriptive signatures |
| `action_plans.yaml` | Playbooks and response ladder |
| `prompts/` | Model prompts; only `narrative.v1` is used |

Every score and insight records the hash of the rules that produced it.

**Deployment:** one multi-stage Docker image, non-root user, port 8080, health check, runs offline. `docker-compose.yml`
has an optional local model profile.

**Scripts** in `code/scripts/`: `run_evaluation.py`, `run_robustness.py`, `run_generalization.py`, `generate_datasets.py`,
`calibrate.py`.

## 15. Tests

75 tests, offline, about 105 seconds.

| File under `code/test/` | Tests |
|---|---:|
| `acceptance/test_acceptance.py` | 7 |
| `api/` (end to end, health, error shape) | 3 |
| `integration/test_pipeline_stubs.py` | 1 |
| `unit/audit`, `unit/datagen`, `unit/graph` (two files), `unit/ingest` | 3 + 3 + 5 + 3 |
| `unit/detection`, `unit/temporal` | 4 + 4 |
| `unit/explain`, `unit/semantic`, `unit/sim`, `unit/review` | 2 + 2 + 2 + 1 |
| `unit/test_guards.py` (evaluation isolation, no hard-coding, no secrets, env file) | 4 |
| `unit/test_models.py`, `unit/test_action_plans_config.py` | 4 + 1 |
| `unit/test_outlook.py`, `unit/test_rw_features.py` | 5 + 7 |
| `unit/test_scoring.py` (how results are marked) | 5 |

## 16. Not implemented

These feature flags are off in `rules.yaml` and have no working feature behind them:

| ID | Feature |
|---|---|
| RW-06 | Owner routing, response timers and notifications (time limits are shown, not tracked) |
| RW-07 | Investigation task checklist |
| RW-08 | Similar cases and duplicate-intake check |
| RW-09 | "What changed since" briefing |
| RW-10 | Governed rule changes with backtest and approval |
| RW-11 | Reviewer feedback analytics |
| RW-12 | What-if sandbox (only a threshold preview exists) |
| RW-13 | Snooze with expiry (dismissal muting does exist) |
| RW-14 | One-page profile of an application or vendor |
| RW-15 | Portfolio heatmap |
| RW-16 | Structured or natural-language search |
| RW-17 | Watchlists |

Also not built: real sign-in, connections to real systems, streaming ingestion, and running more than one instance.

## 17. Known defects and limits

### Evaluation

1. The novel verdict depends on a chosen share (half the records planted). Version A passes only on the last day of the
   window.
2. Novel patterns are not counted as false alerts, and most of those raised are not the planted one (2 of 3 on version A,
   1 of 1 on the version with no risk).
3. Baselines are single untuned thresholds written for this comparison. For the novel story they only need to point at an
   affected system, an easier test than RiskWeave's.
4. All datasets come from one generator, so no result here shows how the system behaves on real data.
5. On 6 of 10 new random seeds the account takeover is raised 3 or 4 days early, during the marketing campaign, and
   counts as a false alert ([`generalization.md`](../artifacts/test-results/generalization.md)).

### Behaviour

6. A restart replays from the first day and clears reviewer decisions, dismissals and records added by hand. Only the
   audit log is kept.
7. There is no authentication unless `API_KEYS` is set: actor and role come from request headers. The `viewer` role
   exists only in the interface; the API rejects it on write calls.
8. Feature flags `rw_04` and `rw_05` are not read by the code. Insight fields for routing, response times, tasks, similar
   cases and suppression are never filled. Promoting a pattern to the taxonomy changes nothing.
9. EWMA, lead–lag, the `novel_label` and `link_adjudicate` prompts, and the `EMBEDDINGS`, `APP_ENV` and `NOTIFY_*`
   settings are not used.
10. Records added by hand are scored at the next day step, so none are scored after the last day of the timeline.

### Data

11. No story plants card-not-present fraud, a defective release or a DDoS attack.
12. There are no transaction totals by channel or region; telemetry has one timestamp; some volumes differ from the
    suggested sizes.
13. The data checker's baseline and account-takeover checks still use dates from the older 70-day data.

### Wording and speed

14. `action_plans.yaml` says a reviewer "(four-eyes) confirms or dismisses", which does not match the permissions in
    section 10.
15. A full replay takes about 30 to 40 seconds, around the project's own 30-second target.
