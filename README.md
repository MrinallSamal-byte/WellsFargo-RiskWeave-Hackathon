# RiskWeave

**Early warning for risks that build up slowly.**
Wells Fargo Code"IT"On Hackathon 2026 · UC04 *Temporal Emergence: Detecting Risk Signals That Develop Over Time* · Team **T18**

RiskWeave reads timestamped risk and operational records day by day, connects them in a knowledge graph, and tells a
risk professional when many small signals add up to something worth investigating. It shows the evidence, what argues
against it, and what is still unknown.

> **Decision support only.** Every insight carries the line *"A risk professional must review before any action."*
> The system recommends. A person decides.

## At a glance

| Question | Answer |
|---|---|
| What goes in | 11 kinds of timestamped record, plus reference data about a fictional bank, over 90 simulated days |
| What comes out | A register of emerging risks, each explained, scored and open to human review |
| How it decides | Knowledge graph, time-series statistics, text similarity and a transparent additive score. No trained model |
| Where a language model is used | Optional rewriting of a summary on request. Off by default. It never decides anything |
| Main result (synthetic data, version A) | 5 of 5 scenarios, 5.5 days average warning, no false `EMERGING` or `NEEDS_INVESTIGATION` alerts. Extra novel patterns do appear |
| How to run | `docker build`, `docker run`, then open `http://localhost:8080` |
| Tests | 75 tests, all run without internet access |
| Technology | Python 3.12, FastAPI, SQLite, NetworkX, SciPy, scikit-learn, React 18, TypeScript, Docker |

New to the topic? Read [`docs/UNDERSTAND.md`](docs/UNDERSTAND.md), a plain-language guide, first.

## Table of Contents

- [Problem](#problem)
  - [The gap](#the-gap)
  - [Who it is for](#who-it-is-for)
  - [What UC04 asks for and where it is met](#what-uc04-asks-for-and-where-it-is-met)
- [Solution](#solution)
  - [The big picture](#the-big-picture)
  - [Core user flow](#core-user-flow)
  - [Statuses](#statuses)
  - [Screens](#screens)
  - [A worked example](#a-worked-example)
- [Architecture](#architecture)
  - [System layers](#system-layers)
  - [One simulated day](#one-simulated-day)
  - [Time, determinism and concurrency](#time-determinism-and-concurrency)
  - [Data](#data)
  - [Ingestion](#ingestion)
  - [Temporal analytics](#temporal-analytics)
  - [Knowledge graph](#knowledge-graph)
  - [Detection](#detection)
  - [Novel pattern discovery](#novel-pattern-discovery)
  - [Explainability](#explainability)
  - [Risk score and forecast](#risk-score-and-forecast)
  - [AI and language models](#ai-and-language-models)
  - [Human review](#human-review)
  - [Audit trail](#audit-trail)
  - [Database](#database)
  - [API reference](#api-reference)
  - [Configuration](#configuration)
- [How to run](#how-to-run)
- [Testing and results](#testing-and-results)
- [Known limitations](#known-limitations)
- [Tech stack](#tech-stack)
- [Security](#security)
- [Repository map](#repository-map)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [Glossary](#glossary)
- [Team](#team)

---

## Problem

### The gap

Large operational risks rarely arrive as one loud alarm. They build up as small things spread across separate systems:

- a software release that quietly drops a field,
- a control that keeps passing when it should fail,
- a rise in failed logins,
- two customer complaints,
- a small loss.

Each record looks harmless alone. Together, over two weeks, they can describe a fraud or an outage that has not happened
yet. Tools that watch one number at a time miss this, and they also raise alarms on harmless spikes such as a marketing
campaign.

An analyst needs a system that joins weak signals across time and across systems, says how sure it is, says what it does
not know, and keeps a record that can be audited.

### Who it is for

| User | What they get |
|---|---|
| Risk analyst | A ranked list of what needs attention, with the evidence behind each item |
| Risk reviewer | The ability to confirm, challenge or dismiss, with reasons recorded |
| Control owner | Which controls are failing, overdue or under pressure |
| Auditor | A tamper-evident record of what the system saw, concluded and what people did |

### What UC04 asks for and where it is met

**Expected outcomes**

| Outcome | How RiskWeave handles it | Result on version A |
|---|---|---|
| 1. True temporal emergence (must have) | Evidence accumulates; status becomes *Emerging* only when the case holds without doubtful evidence | Account takeover raised 7 days before the loss; capacity exhaustion 4 days before the outage |
| 2. No material emergence | Safety checks, plus discounting of activity explained by a known business event | The cashback campaign raises no alert of its own |
| 3. Ambiguous emergence | Wide gap between low and high estimates leads to *Needs investigation* | The vendor case is raised for investigation, not as a conclusion |
| 4. Novel pattern discovery (good to have) | Clustering of records that fit no known risk type | The duplicate-debit pattern is found on the last day of its window; other novel patterns also appear |

**Core requirements** (numbering from the problem statement)

| # | Requirement | Where |
|---|---|---|
| 5 | Ingest synthetic, timestamped records over a configurable timeline | `sim/`, `ingest/`; `SIM_START`, `SIM_END`, `SIM_STEP`; API and CSV upload |
| 6 | At least three artifact types | All six named types (issues, OREs, incidents, control tests, defects, KRIs) and five more |
| 7 | Knowledge graph of risks, failure modes, controls, applications, processes, organisation and evidence | [Knowledge graph](#knowledge-graph) |
| 8 | Semantic matching, graph reasoning and temporal analysis | `semantic/`, `graph/`, `temporal/` |
| 9 | Accumulation, persistence, rising frequency or severity | Score factors *accumulation*, *persistence*, *trend* |
| 10 | Insight naming the risk and affected entities | `explain/insight_builder.py` |
| 11 | Detect within an acceptable window | [Testing and results](#testing-and-results) |
| 12 | Do not alert on unrelated look-alike activity | Safety checks G1 to G6, `EXPLAINED_BY` links, noise checks NL-1 to NL-7 |
| 13 | Explainable timeline and graph path | Timeline, reasoning and graph tabs of each risk |
| 14 | Audit trail of records, graph changes, reasoning and reviewer actions | [Audit trail](#audit-trail) |

**Constraints met:** only synthetic data; no autonomous risk decisions; reasoning is explainable and audited;
open-source libraries only; runs without paid services.

---

## Solution

RiskWeave is one web application in one container. It replays a timeline one day at a time. Each day it:

1. takes in the records that have *arrived* by that day,
2. compares system readings with what is normal,
3. links records to systems, controls and risk types in a knowledge graph,
4. scores each possible risk from parts you can inspect,
5. applies safety checks before raising anything,
6. writes up the evidence, the counter-evidence and the open questions.

### The big picture

```mermaid
flowchart TB
    subgraph SRC["Timestamped sources"]
        A1["Incidents, issues, losses"]
        A2["Control tests, KRIs, defects"]
        A3["Security alerts, complaints"]
        A4["Changes, business events"]
        A5["Hourly telemetry"]
    end
    SRC --> ING["Ingest<br/>mask, validate, dedupe"]
    ING --> TMP["Temporal analytics<br/>baselines, episodes, bursts, gaps"]
    ING --> KG["Knowledge graph<br/>8 linkers"]
    TMP --> KG
    KG --> DET["Detection<br/>weights, factors, score,<br/>bounds, safety checks"]
    DET --> INS["Explained insight"]
    INS --> HUM(["Risk professional decides"])
    HUM -- "challenge or dismiss" --> DET
    ING -.-> AUD[("Hash-chained<br/>audit log")]
    DET -.-> AUD
    HUM -.-> AUD
```

### Core user flow

```mermaid
flowchart TD
    A0["Open the Dashboard"] --> A["Open Risk Radar, or follow a notice"]
    A --> B["Pick the highest-ranked risk"]
    B --> C["Read Why now? and the evidence over time"]
    C --> D{"Does the evidence hold up?"}
    D -- "one link looks wrong" --> E["Challenge that evidence<br/>score recalculates at once"]
    E --> C
    D -- "not sure" --> F["Acknowledge, start investigation,<br/>request information or add a note"]
    D -- "not a risk" --> G["Dismiss with a reason<br/>stays quiet unless it grows"]
    D -- "yes" --> H["Escalate; a reviewer confirms"]
    F --> I["Export the evidence pack"]
    G --> I
    H --> I
    I --> J["Every step is in the audit trail"]
```

### Statuses

| Status | Meaning | What to do |
|---|---|---|
| `NONE` | Not enough to track | Nothing |
| `WATCH` | Early weak signals | Nothing yet |
| `NEEDS_INVESTIGATION` | Could be serious, but evidence is missing or conflicting | Someone checks |
| `EMERGING` | The case holds even without the doubtful evidence | Review now |
| `NOVEL_CANDIDATE` | Related records that fit no known risk type | Take a look |
| `RESOLVING` | Raised earlier, now fading | Confirm it is over |
| `CLOSED` | Stayed quiet long enough | Nothing |

These are recommendations. `ESCALATED`, `DISMISSED` and `CONFIRMED` are *review statuses* that only a person can set.

### Screens

```mermaid
flowchart LR
    APP["RiskWeave web app"]
    APP --> M["Monitor"]
    APP --> I["Investigate"]
    APP --> G["Govern"]
    M --> M0["Dashboard  /"]
    M --> M1["Risk Radar  /radar"]
    M --> M2["Signals  /signals"]
    M --> M3["Data Health  /data-health"]
    M1 --> R["One risk  /insights/:id"]
    I --> I1["Knowledge Graph  /graph"]
    I --> I2["Controls  /controls"]
    I --> I3["Playbooks  /playbooks"]
    G --> G1["Human oversight  /oversight"]
    G --> G2["Audit Trail  /audit"]
    G --> G3["Evaluation  /evaluation"]
    G --> G4["How it works  /about"]
```

| Screen | What you see |
|---|---|
| **Dashboard** | The landing page: one sentence on what to do first; confidence over time for each raised risk against the watch and emergence lines; where every tracked risk stands; records per day by source; review status; feed health; control results; most-mentioned systems. A three-step guide on first visit |
| **Risk Radar** | Summary figures; the risk register (status, score, confidence, records per day, next 7 days, owner and due date); a likelihood by impact risk map; hypotheses being tracked |
| **One risk** | Previous / next through the queue; score, confidence, evidence count, safety checks and owner; key dates; what is being tested; evidence over time; score and forecast; review panel; tabs *Why now?*, *Action plan*, *Timeline*, *Evidence*, *Why it fired*, *Graph*, *Impact & controls*, *Uncertainty*, *Activity* |
| **Signals** | What has come in, by source and severity; each record in plain words, with the raised risk it supports; set-aside records hidden unless asked for; telemetry charts; quarantined records; adding a record by hand |
| **Data Health** | Each feed's freshness, delay, volume and status |
| **Knowledge Graph** | Evidence on the left, the chosen item in the middle, controls and systems on the right |
| **Controls** | Failing, untested and overdue controls; coverage gaps |
| **Playbooks** | Per risk category: owner, objective, do now, investigate, contain, escalate when |
| **Human oversight** | Thresholds, safety checks, response times, role matrix, a preview-only threshold what-if |
| **Audit Trail** | Every recorded event (this replay, or everything kept), activity charts, chain verification, export |
| **Evaluation** | Scenario verdicts against simple baselines; the committed results until an admin runs a fresh one |
| **How it works** | A short on-screen explanation and the running configuration |

**Also available everywhere**

- Time controls in the top bar: timeline scrubber, `1d`, `7d`, play and pause.
- A notice with a Review button whenever the replay raises a risk.
- A sidebar toggle in the top bar; the app works on phones, tablets and laptops, and every clickable row works from the keyboard.
- Command palette: `Ctrl+K` (or `Cmd+K`, or `/`). `.` moves one day forward, `>` moves seven.
- **Ask a question:** an assistant that answers from data already loaded (for example *"what needs action today?"*).
  It is rule-based, works offline and uses no language model.
- Role switcher: Viewer, Analyst, Reviewer, Admin.

### A worked example

Capacity exhaustion at Day 70 of the main test data:

| Step | Value |
|---|---|
| Likelihood (today's confidence) | 94% |
| Impact = 0.35 × observed harm (100%) + 0.35 × record severity (66%) + 0.30 × processes affected (100%) | 88% |
| Likelihood × impact | 83 out of 100 |
| Controls are 90% weak, so they take off only 4% | |
| **Risk score** | **80, Critical, priority P1** |
| 7-day forecast of likelihood | 87%, range 78% to 93% |

---

## Architecture

![How RiskWeave works: records arrive and are cleaned, checked for change over time and connected in a knowledge graph, then scored, explained and shown to a person who decides](artifacts/arch/architecture.png)

The picture reads from top to bottom, with the shared parts (rules, clock, database, audit log) down the right side.
Click it to see it full size.

RiskWeave is one program in one container. It serves the web page and the API on port 8080 and keeps everything in one
SQLite database. The rest of this section shows each part in more detail. See also the
[data-flow picture](artifacts/arch/data-flow.png) and [architecture notes](artifacts/arch/ARCHITECTURE.md).

### System layers

```mermaid
flowchart TB
    U["Web page in the browser<br/>React"] --> API["Server and API<br/>FastAPI, port 8080"]
    IN["Records<br/>CSV files or API"] --> CORE
    CFG["Rules<br/>YAML files"] --> CORE
    API --> CORE["Daily processing<br/>collect, connect, detect, explain"]
    CORE --> DB[("SQLite database<br/>and audit log")]
```

| Module (`code/src/riskweave/`) | Responsibility |
|---|---|
| `models/` | Pydantic contracts shared by all modules; unknown fields are rejected |
| `db/` | Table definitions, WAL setup, repositories, transactions |
| `sim/` | Simulated clock; step, run, play, pause, reset under a lock |
| `ingest/` | Arrival queue, field mapping, masking, validation, versions and duplicates |
| `temporal/` | Baselines, anomaly episodes, bursts, gaps, trend tests, feed health |
| `semantic/` | TF-IDF text matching with a domain word list |
| `graph/` | Versioned graph store, linkers, path scoring, blast radius, export |
| `detection/` | Evidence weights, factors, score, bounds, safety checks, state machine, novel patterns |
| `explain/` | Insight builder, narratives, timeline, sensitivity, evidence packs, risk outlook |
| `llm/` | Optional model clients, input cleaning, offline stub |
| `review/` | Human review actions, permissions, version locking |
| `audit/` | Append-only hash chain and its verifier |
| `evaluation/` | Scenario verdicts, baselines, reports. The only module allowed to read expected answers |
| `api/` | HTTP routes, roles, errors |
| `main.py`, `runtime.py`, `settings.py` | Start-up, wiring, environment and rules loading |

Also under `code/src/`: `datagen/`, the seeded synthetic data generator and validator.

### One simulated day

```mermaid
sequenceDiagram
    participant R as Runner
    participant P as Pipeline
    participant S as Stages
    participant A as Audit log
    R->>R: lock and open one transaction
    R->>P: run_tick(sim_now)
    P->>A: TICK_STARTED
    P->>S: 1. arrival queue, records due by now
    S-->>P: records
    P->>S: 2. ingest, source types in sorted order
    S-->>P: accepted, quarantined, late
    P->>S: 3. temporal analytics
    S-->>P: episodes and data gaps
    P->>S: 4. graph linkers
    S-->>P: graph changes
    P->>S: 5. detection and novel patterns
    S-->>P: scores and status changes
    P->>S: 6. build insights that changed
    P->>A: TICK_COMPLETED
    P-->>R: summary, also pushed to the browser
    R->>R: commit and advance the clock
```

### Time, determinism and concurrency

**Two timestamps.** A record has the time something happened (`event_time`) and the time the organisation learned of it
(`available_at`). On any day, only records with `available_at <= sim_now` are visible. This stops the system from using
knowledge it could not have had.

```mermaid
flowchart LR
    E["Something happens<br/>event_time: Monday"] -. "reported four days later" .-> A["Record arrives<br/>available_at: Friday"]
    A --> V["Visible from Friday's tick onward<br/>flagged LATE_ARRIVAL because the delay is over 48 hours"]
```

Telemetry is the exception: it has one timestamp, so it is treated as known when measured.

**Determinism.** Pipeline logic uses the simulated time, never the wall clock. Iteration is sorted and random steps are
seeded. The same data, rules and seed give the same results; a *determinism hash* checks this. Every score snapshot and
insight stores the `config_hash` of the rules that produced it.

**Concurrency.** The replay thread changes the in-memory graph while requests read it. Writes take a lock, and readers
work on a frozen copy.

```mermaid
flowchart LR
    W["Replay thread"] -- "writes under lock" --> G[("Shared in-memory graph")]
    G -- "frozen copy taken under lock" --> V["read_view()"]
    V --> H["API request handlers"]
```

### Data

All data is synthetic and describes a fictional bank, **Meridian Digital Bank**. The timeline is 90 days:
Day 1 = 2026-09-01, Day 90 = 2026-11-29 (UTC). Column-level detail is in
[`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md).

![How the data is made and used: a seeded script builds a fictional bank and 90 days of records, keeps the expected answers apart, makes five versions, feeds the app one day at a time and then marks the results](artifacts/arch/data-generation.png)

Click the picture to see it full size.

#### Record types

| Type | File | Source system | Rows (version A) | Source reliability | Weight half-life (days) |
|---|---|---|---:|---:|---:|
| `ORE` operational risk event | `operational_risk_events.csv` | grc | 11 | 0.95 | 14 |
| `CONTROL_TEST` | `control_tests.csv` | grc | 14 | 0.90 | 21 |
| `INCIDENT` | `incidents.csv` | itsm | 46 | 0.90 | 7 |
| `KRI` observation | `kri_observations.csv` | grc | 396 | 0.85 | 7 |
| `ISSUE` | `issues.csv` | grc | 17 | 0.85 | 7 (open issues do not fade) |
| `DEFECT` | `defects.csv` | alm | 107 | 0.70 | 7 |
| `SECURITY_ALERT` | `security_alerts.csv` | siem | 1,263 | 0.60 | 7 |
| `COMPLAINT` | `customer_complaints.csv` | crm | 1,579 | 0.55 | 7 |
| `CHANGE` | `change_events.csv` | itsm | 139 | 0.40 | 7 |
| `BUSINESS_EVENT` | `business_events.csv` | ops | 2 | 0.30 | 7 |
| `TELEMETRY` | `telemetry_hourly.csv` | apm | 110,160 | via episodes | |
| `ANOMALY_EPISODE` (derived) | built from telemetry | temporal | | 0.75 | 7 (open ones do not fade) |
| `BURST_EPISODE` (derived) | built from alerts and complaints | temporal | | 0.70 | 7 (open ones do not fade) |

With reference data, version A has about 113,900 rows.

#### Severity (turned into a 0 to 1 scale)

| Source | Mapping |
|---|---|
| Incident | Sev1 1.0, Sev2 0.75, Sev3 0.50, Sev4 0.25 |
| Issue | Critical 1.0, High 0.75, Medium 0.50, Low 0.25 |
| Defect | P1 0.90, P2 0.65, P3 0.40, P4 0.20 |
| Control test | Ineffective 0.90, Partially effective 0.60, Not tested 0.30, Effective 0.0 |
| KRI | Red 0.90, Amber 0.50, Green 0.10 |
| Security alert | Critical 1.0, High 0.75, Medium 0.45, Low 0.20 |
| Change | High 0.60, Medium 0.35, Low 0.15 |
| Complaint | Confirmed fraud 0.75, otherwise 0.35 |
| Business event | 0.20 |

#### The fictional bank

| Kind | Items |
|---|---|
| Applications (11) | Mobile Banking App, Online Banking Web, Identity & Authentication, Fraud Decisioning Engine, P2P Transfer, Payment Gateway, Card Processing, Ledger & Settlement, Notification Service, Marketing Campaign Platform, Customer Support CRM |
| Business processes (6) | Customer authentication, P2P transfers, Card payment authorisation, Settlement & reconciliation, Disputes & refunds, Promotions & campaigns |
| Vendors (4) | SwiftText Messaging, VaultCore Tokenization, DeviceSig Labs, NimbusCloud Hosting |
| Org units (7) | Digital Payments Ops, Fraud Ops, Cyber Security Ops, Platform Engineering, Customer Experience & Support, Third-Party Management, Finance Ops |
| Controls (9) | Step-up OTP; Device binding & P2P velocity rule; Fraud alert triage within 4h; Credential-stuffing detection; Gateway autoscaling; DB pool saturation alerting; Change approval & post-implementation review; Vendor SLA monitoring; Daily ledger reconciliation |
| KRIs (7) | Confirmed account-takeover cases; Fraud alerts untriaged over 4h; Gateway p95 latency; Tokenisation vendor p95 latency; Ledger reconciliation breaks; Failed login rate; Change failure rate |
| Relationships | 17 application dependencies, 16 application-to-process links, 31 control mappings |

**Risk themes and failure modes**

| Risk theme | Failure modes |
|---|---|
| External Fraud | Account Takeover (`FM-ATO`), Card-Not-Present Fraud (`FM-CNP`) |
| Service Availability & Resilience | Capacity Exhaustion (`FM-CAP`), Volumetric or Application DDoS (`FM-DDOS`) |
| Third-Party Dependency | Third-Party Vendor Degradation (`FM-TPV`) |
| Change & Release Management | Defective Change or Release (`FM-CHG`) |
| Processing Accuracy & Data Integrity | *None on purpose*, so that the planted data problem has to be discovered |

**Telemetry metrics (11):** CPU, database pool use, device fingerprint null rate, duplicate postings, error rate,
p95 latency, login attempts, OTP delivery success, refund count, request count, token call error rate.

#### Planted scenarios

```mermaid
gantt
    title Version A, 90 days
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Baseline
    Quiet baseline, Days 1 to 34        :done, base, 2026-09-01, 2026-10-05
    section Ambiguous
    SCN-4 vendor window                 :active, s4, 2026-10-13, 2026-10-23
    section Decoy
    SCN-3 cashback campaign             :s3, 2026-10-14, 2026-10-21
    section Real risks
    SCN-1 detection window              :crit, s1, 2026-10-17, 2026-10-24
    SCN-1 customer loss                 :milestone, m1, 2026-10-25, 0d
    SCN-2 detection window              :crit, s2, 2026-10-28, 2026-11-01
    SCN-2 outage                        :milestone, m2, 2026-11-01, 0d
    section Novel
    SCN-5 duplicate debits window       :s5, 2026-10-28, 2026-11-06
```

| Scenario | Story | Right answer |
|---|---|---|
| SCN-1 account takeover | A release leaves the device ID empty; the velocity rule silently passes it; credential stuffing rises; one-time codes fall back to email; small losses grow into a large one | `EMERGING` before the loss |
| SCN-2 capacity | The gateway's database pool is cut; use and timeouts climb; autoscaling only watches CPU; a short recovery; then an outage | `EMERGING` before the outage |
| SCN-3 campaign | A planned cashback campaign drives 60% more traffic and promotional complaints while the system stays healthy | No alert |
| SCN-4 vendor | A late incident, 40 hours of missing telemetry, a vendor notice saying all is normal, and a stale control test | `NEEDS_INVESTIGATION`, never `EMERGING` |
| SCN-5 duplicate debits | A broken retry safeguard posts payments twice; no failure mode covers it | `NOVEL_CANDIDATE` |

**Noise and false leads** that must stay quiet: NL-1 to NL-7, including isolated spikes, a mistaken family-member
transfer, bot and card-testing bursts that were blocked, coincidental changes, and a day when the security feed goes
silent.

#### Dataset versions

| Version | What changes | Purpose |
|---|---|---|
| A main | | The only version used for building and tuning |
| B reseed | New random seed | Same story, different noise |
| C shifted | The two real risks start two weeks later | Timing independence |
| D null | Baseline, noise and decoys only | Nothing should reach investigation |
| E hard | Security-alert feed removed, noisier background | Weaker evidence |

### Ingestion

```mermaid
flowchart TB
    R["Raw record"] --> M["Map fields<br/>source_mappings.yaml"]
    M --> P["Mask personal data"]
    P --> V{"Valid?"}
    V -- "no" --> Q["Quarantine with reasons"]
    V -- "yes" --> D{"Seen before?"}
    D -- "same content" --> X["Ignore duplicate"]
    D -- "older version" --> H["Keep as history"]
    D -- "new or newer" --> S["Store signal with quality flags"]
```

- **Masking:** email addresses, US-format phone numbers, IBANs, card numbers that pass the Luhn check, and IPv4
  addresses outside the documentation ranges.
- **Quarantine reasons:** `MISSING_ID`, `INVALID_TIMESTAMP`, `UNPARSEABLE_EVENT_TIME`, `UNPARSEABLE_AVAILABLE_AT`,
  `FUTURE_EVENT`, `EVENT_AFTER_SIM_END`, `EVENT_AFTER_AVAILABLE_AT`, `PAYLOAD_TOO_LARGE`, `UNSERIALIZABLE_PAYLOAD`,
  `MISSING_TELEMETRY_KEY`, `INVALID_NUMERIC_VALUE`, `NON_NUMERIC_METRIC`, `INVALID_METRIC_NAN_INF`.
- **Quality flags:** `LATE_ARRIVAL` (over 48 hours), `UNRESOLVED_ENTITY`, `PII_MASKED`, `NEAR_DUPLICATE_COMPLAINT`,
  `BACKDATED`, `PLANNED_EVENT`, `CLOCK_SKEW_CLAMPED`, `NAIVE_TIMESTAMP`, `AVAILABLE_AT_DEFAULTED`,
  `MISSING_AVAILABLE_AT`, `NEGATIVE_LOSS_CLAMPED`, `UNKNOWN_SEVERITY`, `EMPTY_TEXT`, `EMPTY_DESCRIPTION`.
- **Retractions:** cancelled and false-positive records, and complaints closed as customer error, family member or no
  fault found, carry no weight. So does a near-identical complaint within one hour on the same channel.
- **Telemetry** takes a faster, vectorised path.

### Temporal analytics

```mermaid
flowchart LR
    T["Hourly readings"] --> B["Baseline from the past 14 days<br/>median and MAD, same hour and day type"]
    B --> Z["Robust z-score"]
    Z --> E["Anomaly episodes"]
    AC["Alerts and complaints<br/>daily counts per system and category"] --> PB["Poisson burst test"]
    PB --> BE["Burst episodes"]
    T --> GP["Gaps of 6 or more hours"]
    E --> S["Fed into the graph as signals"]
    BE --> S
    GP --> U["Wider uncertainty"]
```

| Item | Rule |
|---|---|
| Robust z-score | `(value − median) / (1.4826 × MAD)`; the last 24 hours are left out of the baseline; at least 48 points needed |
| Episode opens | CUSUM over daily z exceeds 4.0 (slack 0.5), **or** 3 of the last 5 days above 2, **or** 4 or more hours above 2 with the daily mean above 2 |
| Isolated spike | One hour above 6 without the above; severity cut to 30% |
| Episode closes and reopens | Closes after 2 normal days; reopening within 5 days counts as a recurrence |
| Episode severity | `min(1, peak z / 5)` |
| Burst | Count of at least 3 with Poisson upper-tail probability below 0.01 against the 14-day rate (floor 0.5 a day) |
| Rising frequency | Poisson rate-ratio test, last 7 days against the 14 before |
| Rising severity | Mann–Kendall (Kendall's tau) |
| Feed health | `SILENT`: nothing for over 3 times the usual interval. `DEGRADED`: 95th percentile delay over 48 hours, unusual volume, or quarantined records. Otherwise `HEALTHY` |

Silence is never read as good news.

### Knowledge graph

The graph is stored twice: as versioned rows in SQLite (`valid_from`, `valid_to`, so it can be read *as of* any day)
and as a NetworkX multi-graph in memory.

```mermaid
flowchart LR
    SIG["Signal<br/>record or episode"]
    FM["FailureMode"]
    TH["RiskTheme"]
    CTL["Control"]
    APP["Application"]
    PRC["Process"]
    VND["Vendor"]
    OU["OrgUnit"]
    KRI["KRIDefinition"]

    SIG -- "INDICATES" --> FM
    SIG -- "AFFECTS" --> APP
    SIG -- "AFFECTS" --> PRC
    SIG -- "TESTS" --> CTL
    SIG -- "OBSERVES" --> KRI
    SIG -- "RELATED_TO, PRECEDES, CONTRADICTS,<br/>EXPLAINED_BY, INTRODUCED_BY, REMEDIATES" --> SIG
    FM -- "BELONGS_TO" --> TH
    CTL -- "MITIGATES" --> FM
    CTL -- "OPERATES_ON" --> APP
    APP -- "DEPENDS_ON" --> APP
    APP -- "DEPENDS_ON" --> VND
    APP -- "SUPPORTS" --> PRC
    OU -- "OWNS" --> APP
    OU -- "OWNS" --> CTL
    KRI -- "MONITORS" --> FM
```

By Day 70 of version A the graph has 971 nodes and 10,615 current links.

#### The eight linkers, in order

```mermaid
flowchart TB
    S["New or changed signal"] --> L1["1 Explicit IDs"]
    L1 --> L2["2 Entity inference"]
    L2 --> L3["3 Text meaning"]
    L3 --> L4["4 Graph path and combine"]
    L4 --> L5["5 Timing"]
    L5 --> L6["6 Explained by"]
    L6 --> L7["7 Contradiction"]
    L7 --> L8["8 Remediation"]
    L8 --> G[("Versioned links")]
```

| Linker | Creates | Rule in brief |
|---|---|---|
| Explicit | `AFFECTS`, `TESTS`, `OBSERVES`, `INTRODUCED_BY`, `REMEDIATES` | The record names the item or change |
| Entity inference | `AFFECTS`, `INDICATES` | Process named in the text; applications a control, vendor or KRI relates to. A KRI that monitors a failure mode indicates it (0.90) when Amber, Red or rising |
| Semantic | `INDICATES`, `RELATED_TO` | Text similarity to each failure mode; related records share a system within 14 days (top 5) |
| Graph path | `INDICATES` | Best path from the record's systems to a failure mode, damped by distance; then combines all evidence |
| Temporal | `PRECEDES`, `INTRODUCED_BY` | Same failure mode within 7 days; harm within 72 hours after a change on a related system |
| Explained by | `EXPLAINED_BY` | A campaign, holiday, market event or planned maintenance that overlaps in time and system |
| Contradiction | `CONTRADICTS` | Effective control test, vendor "all operational" notice, green KRI, or no-fault-found complaint set against harm |
| Remediation | `REMEDIATES` | A fix on the same application with similar wording to an earlier defect |

**Text matching.** Cosine similarity of TF-IDF vectors: 60% words (1 and 2 word phrases) and 40% character groups
(3 to 5 characters), with a domain synonym list. The vectoriser is fitted once on the taxonomy, control names, synonym
list and a small fixed corpus, never on the test records. Confidence is
`clip((similarity − 0.18) / 0.32, 0, 1) × 0.85`, reduced by 30% if the record names no system.

**Combined link confidence** (noisy-OR):

```text
combined = 1 − (1 − explicit) × (1 − semantic) × (1 − 0.8 × graph path)
```

It is halved when the record refers to an unknown entity, is zero when retracted, and is kept from 0.15. A record counts
as evidence for a risk from **0.30**.

### Detection

```mermaid
flowchart TB
    A["Signals linked to a failure mode<br/>last 21 days, link at least 0.30"] --> B["Group by connected systems<br/>each group is a hypothesis"]
    B --> C["Weigh each record"]
    C --> D["Compute eight supporting factors<br/>and one opposing factor"]
    D --> E["Add up log-odds to get p_mid"]
    E --> F["Re-score without doubtful evidence: p_pess<br/>Re-score filling the blind spots: p_opt"]
    F --> G["Safety checks G1 to G6 and momentum"]
    G --> H["State machine with hysteresis"]
    H --> I{"Material change?"}
    I -- "yes" --> J["New insight version"]
```

#### Hypotheses

For each failure mode, supporting records are grouped by the systems they touch and how those systems connect. Groups
sharing at least half their records are merged. A hypothesis keeps its identity from day to day while its set of systems
overlaps by at least 30%.

#### Weight of one record

```text
weight = severity × link confidence × source reliability × age decay
         × explained (0.2 if explained by a known event)
         × disputed (0.5 if a reviewer challenged it)
         × isolated (0.3 if a single spike)
```

Age decay is `0.5 ^ (age in days / half-life)`.

#### Factors (each from 0 to 1)

| Factor | Weight | How it is computed |
|---|---:|---|
| Accumulation | +2.8 | `1 − e^(−total weight / 2)` |
| Diversity | +1.2 | `(record types with weight ≥ 0.10, minus 1) / 3`; changes and business events excluded |
| Independence | +0.4 | `(distinct source systems − 1) / 3` |
| Persistence | +0.9 | `(active days in the last 14) / 7`, boosted 15% per recurrence, up to two |
| Trend | +1.6 | 60% rise in frequency (if statistically supported) + 40% rise in severity |
| Control weakness | +1.1 | Ineffective test 0.90, partial 0.60, not tested 0.30, open control issue 0.50, control KRI Red 0.70 or Amber 0.40; the highest wins |
| Spread | +0.4 | `(systems, processes, vendors and controls in scope − 1) / 4` |
| Impact | +1.4 | Largest of loss size (log scale), customers affected out of 5,000, complaint burst severity |
| Counter-evidence | −2.0 | `1 − e^(−(counter weight + half the weight removed by explanations) / 1.5)` |

```text
logit = −4.3 + Σ (weight × factor)
p_mid = 1 / (1 + e^(−logit))
```

Each factor's contribution is stored and shown, so the number can be argued with.

#### Three estimates and an interval

| Estimate | Question it answers |
|---|---|
| `p_pess` (low) | What if evidence pointing at unknown entities does not count? All counter-evidence kept |
| `p_mid` (likely) | The score as the evidence stands |
| `p_opt` (high) | What if unknown entities are real, late records are recent, missing telemetry hid bad readings, and the contradictions are wrong? |

Always `p_pess ≤ p_mid ≤ p_opt`. An 80% interval comes from a Beta distribution whose sample size is the number of
meaningful records (at most 20) times data quality.

#### Safety checks

| Check | Requirement | Stops |
|---|---|---|
| G1 | At least 3 records with weight ≥ 0.10 | Thin cases |
| G2 | At least 3 record types | Single-source noise |
| G3 | Evidence spread over at least 3 days | One-off bursts |
| G4 | No single record above 60% of the weight | One loud event |
| G5 | Counter-evidence below 0.60 | Explained activity |
| G6 | At least one record from a person or system of record | Alerts built only from readings |

**Momentum**, a further condition for *Emerging*: the trend is rising, or accumulation is at least 0.65, or impact at
least 0.40. (This one is set in `detection/engine.py`, not in `rules.yaml`.)

#### State machine

```mermaid
stateDiagram-v2
    [*] --> NONE
    NONE --> WATCH : p_mid 0.30 or more
    NONE --> NEEDS_INVESTIGATION : serious but doubtful
    NONE --> EMERGING : strong case
    WATCH --> NEEDS_INVESTIGATION : serious but doubtful
    WATCH --> EMERGING : strong case
    WATCH --> NONE : 5 days below 0.30
    NEEDS_INVESTIGATION --> EMERGING : doubts resolved
    EMERGING --> NEEDS_INVESTIGATION : doubts appear and p_mid below 0.50
    EMERGING --> RESOLVING : below 0.50 for 3 days
    NEEDS_INVESTIGATION --> RESOLVING : below 0.50 for 3 days
    RESOLVING --> EMERGING : returns
    RESOLVING --> NEEDS_INVESTIGATION : returns
    RESOLVING --> CLOSED : 7 days below 0.30
    CLOSED --> WATCH : new evidence
```

| Status | Entry condition |
|---|---|
| `EMERGING` | `p_pess ≥ 0.74`, all of G1 to G6, and momentum |
| `NEEDS_INVESTIGATION` | Any of: (a) `p_opt ≥ 0.74 > p_pess`, at least 2 types, G4, and either G1 or a data gap with a wide spread; (b) `p_mid ≥ 0.50`, a contradiction, 2 types and a spread of at least 0.20; (c) `p_mid ≥ 0.74` and 2 types, where G1, G4 and G5 pass but another check fails |
| `WATCH` | `p_mid ≥ 0.30` and at least 2 meaningful records |

**Why hysteresis:** real problems pause. A weekend or temporary fix should not drop a risk.

**Dismissed risks** stay quiet unless the score rises by at least 0.15 **and** at least 2 new records arrive.

**Scenario signatures.** Four known sequences (control erosion to fraud loss, capacity squeeze, vendor degradation,
change regression) are matched for explanation only. They never change a score.

### Novel pattern discovery

```mermaid
flowchart TB
    A["Signals of the last 14 days"] --> B["Keep the unexplained ones<br/>weak match to every failure mode"]
    B --> C["Link pairs that share systems,<br/>wording and timing"]
    C --> D["Louvain communities<br/>fixed seed"]
    D --> E{"At least 4 records, 3 types,<br/>3 days, enough weight, rising,<br/>2 non-derived records?"}
    E -- "no" --> X["Ignored"]
    E -- "yes" --> F{"Score 0.60 or more and<br/>seen on 3 days running?"}
    F -- "yes" --> G["NOVEL_CANDIDATE<br/>keywords and closest known mode"]
```

For a novel pattern, the percentage describes how strongly the records hang together. The six safety checks and the
low and high estimates are not computed for it.

### Explainability

Each insight is a versioned document containing:

- title, status, review status, failure mode, affected entities and their roles,
- likely, low and high estimates with an 80% interval,
- when the first signal appeared, when watching began and when it became significant,
- factor contributions and safety check results,
- evidence, counter-evidence, uncertainty reasons and open questions,
- suggested investigation steps, graph paths, temporal patterns,
- a narrative in which every sentence cites evidence IDs,
- blast radius, trend extrapolation and control tests to run,
- `config_hash`, engine version and the decision-support disclaimer.

| Counter-evidence | Weight |
|---|---:|
| Latest control test says effective (and covers the period) | 0.50 (0.25 if it does not cover it) |
| Vendor says everything is operational | 0.30 |
| Retracted or false-positive record (at most 3) | 0.30 |
| Incident resolved with no customer impact | 0.20 |
| KRI back to green | 0.20 |

**Uncertainty reasons:** `DATA_GAP`, `LATE_ARRIVAL`, `CONTRADICTION`, `UNRESOLVED_ENTITY`, `THIN_EVIDENCE`,
`SINGLE_SOURCE`.

**Tools for challenge:** leave-one-out sensitivity (how the score moves without each record or source type), timeline
with thresholds and gaps, graph path, and exports as a self-contained HTML pack, a ZIP with a SHA-256 manifest, or JSON.

**Operational pack**

| Feature | What it adds |
|---|---|
| RW-01 Blast radius | What depends on the affected systems, up to 4 steps, weighted by criticality |
| RW-02 Trajectory | Robust trend of the score and a non-binding estimate of when it would cross the line |
| RW-03 Control advisor | Tests to run (stale, partial, overdue, implicated) and portfolio coverage gaps |
| RW-04 Evidence pack | HTML and ZIP export for a committee or file |
| RW-05 Data health | Silent and degraded feeds |

Features RW-06 to RW-17 (routing and SLA timers, task checklists, similar cases, briefings, governed rule changes,
feedback analytics, what-if sandbox, suppression, entity profiles, portfolio heatmap, search, watchlists) are **planned,
switched off and not built**. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

### Risk score and forecast

Advice only. Computed when the screen asks, never stored, and never fed back into scores, checks or alerts.

```mermaid
flowchart LR
    L["Likelihood<br/>today's p_mid"] --> S["Score 0 to 100"]
    I["Impact<br/>0.35 observed harm<br/>0.35 record severity<br/>0.30 processes affected"] --> S
    C["Control weakness"] --> S
    S --> B["Critical, High, Medium, Low<br/>priority P1 to P4"]
    H["Last 7 daily scores"] --> F["Damped Theil-Sen trend<br/>on log-odds"]
    F --> R["Value in 7 days with an 80% range,<br/>or no forecast"]
```

```text
score = 100 × likelihood × impact × (1 − 0.4 × (1 − control weakness))
```

| Rule | Value |
|---|---|
| Bands | Critical 60 and over, High 40 to 59, Medium 20 to 39, Low under 20 |
| Processes affected | `min(1, count / 4)` |
| Control weakness when unknown | Assumed 0.5 and labelled "assumed" |
| Forecast damping | 0.8 per day |
| No forecast when | Not re-scored for more than 2 days, or fewer than 4 daily scores |
| Look-ahead | Only snapshots up to the current day are used |

**Track record** (version A, up to Day 70, 31 past forecasts): average miss **9.8 points**, against **17.3 points** for
assuming nothing changes; Brier score 0.109 against 0.355. This is a small test on synthetic data and says nothing about
accuracy on real data.

**Why no trained prediction model:** there are no real outcomes to train on. Training on our own synthetic data would
only teach a model the answers.

### AI and language models

| Technique | Used for | Can it raise an alert? |
|---|---|---|
| TF-IDF text similarity | Matching wording to risk types and records to each other | Yes, as one input |
| Statistical anomaly and burst detection | Unusual readings and counts | Yes, as one input |
| Knowledge graph reasoning | Connecting evidence across systems | Yes, as one input |
| Community detection (clustering) | Finding unlisted patterns | Yes, as a novel candidate |
| Trend model and score formula | Advice on priority | **No** |
| Large language model | Rewriting a summary, only when asked | **No** |

```mermaid
flowchart TB
    U["User asks to regenerate<br/>a narrative"] --> G{"Provider set and<br/>LLM_SEND_ALLOWED true?"}
    G -- "no" --> F["Built-in offline stub"]
    G -- "yes" --> P["Prompt built from the insight<br/>record text wrapped and trimmed"]
    P --> M["Ollama, Anthropic or<br/>OpenAI-compatible service"]
    M --> V{"Validator passes?"}
    F --> V
    V -- "yes" --> OK["Show the text and log the call"]
    V -- "no" --> T["Keep the template text<br/>log the rejection"]
```

- **Every day's narrative is a template.** A model is called only through the regenerate action.
- **Validator:** every sentence cites an evidence ID that exists; every number, date and code appears in the insight;
  banned phrases that claim an automatic action are rejected; length limits apply.
- **Input cleaning:** angle brackets removed, record text placed inside `<record>` tags, 500 characters per record and
  24,000 per prompt.
- **Logging:** each call is stored with prompt, response, latency and outcome.
- **Prompts** are in `code/config/prompts/`. `narrative.v1` is used; `novel_label.v1` and `link_adjudicate.v1` are
  written but not called.

More: [`docs/AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md`](docs/AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md).

### Human review

A typical path (the service does not force this order):

```mermaid
stateDiagram-v2
    [*] --> UNREVIEWED
    UNREVIEWED --> ACKNOWLEDGED : ACKNOWLEDGE
    ACKNOWLEDGED --> IN_INVESTIGATION : START_INVESTIGATION
    IN_INVESTIGATION --> ESCALATED : ESCALATE
    IN_INVESTIGATION --> DISMISSED : DISMISS
    IN_INVESTIGATION --> CONFIRMED : CONFIRM
    ESCALATED --> CONFIRMED : CONFIRM
    DISMISSED --> UNREVIEWED : REOPEN
    CONFIRMED --> UNREVIEWED : REOPEN
```

| Action | Analyst | Reviewer | Admin | Reason required |
|---|:-:|:-:|:-:|:-:|
| Read screens and data | yes | yes | yes | |
| Move the replay, add records | yes | yes | yes | |
| `ACKNOWLEDGE`, `START_INVESTIGATION` | yes | yes | yes | no |
| `REQUEST_INFO`, `ADD_NOTE`, `ESCALATE` | yes | yes | yes | yes |
| `CHALLENGE_EVIDENCE` | yes | yes | yes | yes |
| `DISMISS` | yes | yes | yes | yes, plus a reason code |
| `APPROVE_ESCALATION` | | yes | yes | no |
| `CONFIRM`, `REOPEN`, `PROMOTE_TO_TAXONOMY` | | yes | yes | yes |
| Reset the replay, run the evaluation | | | yes | |

- **Challenge** halves the weight of that record and re-scores immediately.
- **Dismiss reason codes:** `NOT_A_RISK`, `EXPLAINED_BY_KNOWN_EVENT`, `DUPLICATE`, `INSUFFICIENT_EVIDENCE`, `OTHER`.
- **Four-eyes:** the person who escalated cannot approve that escalation.
- **Version lock:** an action sent with an out-of-date version is refused with `409`.
- `PROMOTE_TO_TAXONOMY` records the request; it does not change the taxonomy.
- **Viewer** is a screen role only. The API accepts `analyst`, `reviewer` and `admin` and refuses write calls from
  anything else.

**Playbook owners and response times**

| Risk theme | Owner |
|---|---|
| External Fraud | Fraud Risk Operations |
| Service Availability & Resilience | Site Reliability / Technology Resilience |
| Third-Party Dependency | Third-Party Risk Management |
| Change & Release Management | Change Advisory Board |
| Processing Accuracy & Data Integrity | Finance Operations / Data Integrity |
| Unmapped patterns | Operational Risk (second line) |

| Status | Targets (shown to users, not enforced by timers) |
|---|---|
| `EMERGING` | Acknowledge in 1 day, investigate in 2, decide in 7 |
| `NEEDS_INVESTIGATION` | Acknowledge in 2 days, request information in 5 |
| `NOVEL_CANDIDATE` | Acknowledge in 3 days |

### Audit trail

```mermaid
flowchart LR
    G["Start value<br/>64 zeros"] --> E1["Entry 1<br/>hash"]
    E1 --> E2["Entry 2<br/>hash"]
    E2 --> E3["Entry n<br/>hash"]
```

```text
hash = SHA-256(previous hash | sequence | event type | object id | payload hash | simulated time)
```

- Database triggers block `UPDATE` and `DELETE` on the log.
- `GET /api/audit/verify` recomputes the whole chain and reports the first broken entry.
- Recorded events include: system start, simulation reset, tick start and end, record ingested, versioned, duplicated or
  quarantined, personal data masked, telemetry batch, episode opened and closed, graph changes, hypothesis created,
  score computed, status change, insight version, reviewer action, export, language model call or rejection, and
  evaluation run.

### Database

SQLite in write-ahead-logging mode, accessed through SQLAlchemy with bound parameters. Each simulated day is written in
one transaction.

```mermaid
erDiagram
    raw_record ||--o{ signal : becomes
    hypothesis ||--o{ score_snapshot : "scored daily"
    hypothesis ||--o| insight : "shown as"
    insight ||--o{ insight_version : has
    insight ||--o{ review_action : receives
    insight ||--o{ llm_call : "may have"
    kg_node ||--o{ kg_edge : connects
    signal ||--o| kg_node : "appears as"
    reference_entity ||--o| kg_node : "appears as"
    episode ||--o| signal : becomes
```

| Table | Holds |
|---|---|
| `reference_entity` | Applications, controls, vendors and other fixed items |
| `raw_record` | Every record as received, with version, checksum, status and flags |
| `signal` | The cleaned, common form of each record |
| `timeseries_point` | Telemetry readings |
| `episode` | Anomaly and burst episodes |
| `kg_node`, `kg_edge` | The graph, with validity dates |
| `hypothesis`, `score_snapshot` | What is tracked and its daily scores |
| `insight`, `insight_version` | What people see, and its history |
| `review_action` | Human decisions |
| `llm_call` | Language model calls |
| `audit_log` | The hash chain |
| `sim_state`, `eval_run` | Clock position and evaluation runs |

### API reference

Interactive documentation is at `/docs` (its viewer files load from the internet).

**Roles:** a request names a person with `X-Actor` and a role with `X-Role`. If `API_KEYS` is set, a valid `X-API-Key`
is required instead. *Any* below means analyst, reviewer or admin; a blank means no role check.

| Method and path | Purpose | Role |
|---|---|---|
| `GET /health` | Liveness, answers while warming up | |
| `GET /api/meta` | Versions, counts, configuration hash | |
| `GET /api/config` | Rules, taxonomy, playbooks, prompts | |
| `GET /api/stream` | Server-sent events for live updates | |
| `GET /api/sim/state` | Clock position | |
| `POST /api/sim/step`, `/run`, `/play`, `/pause` | Move through time | Any |
| `POST /api/sim/reset` | Start again | Admin |
| `POST /api/ingest/records`, `/upload` | Add records as JSON or CSV | Any |
| `GET /api/ingest/quarantine` | Rejected records | |
| `GET /api/signals`, `/api/signals/{signal_id}` | Records, with filters | |
| `GET /api/timeseries` | Telemetry series | |
| `GET /api/graph`, `/graph/path`, `/graph/stats`, `/graph/export` | Graph views; export as JSON, GraphML or Cypher | |
| `GET /api/entities`, `/entities/{entity_id}`, `/entities/{entity_id}/impact` | Items and blast radius | |
| `GET /api/controls/assurance`, `/controls/health` | Control coverage | |
| `GET /api/data-health` | Feed health | |
| `GET /api/hypotheses`, `/hypotheses/{hypothesis_id}/history` | Tracked hypotheses | |
| `GET /api/insights`, `/insights/{insight_id}` | Insights, also by version or date | |
| `GET /api/insights/{insight_id}/versions`, `/timeline`, `/graph`, `/sensitivity` | Detail views | |
| `GET /api/insights/{insight_id}/export` | `html`, `zip` or `json` | |
| `GET /api/insights/{insight_id}/actions` | Review history | |
| `POST /api/insights/{insight_id}/actions` | Record a decision | By action |
| `POST /api/insights/{insight_id}/narrative/regenerate` | Rewrite the narrative | Any |
| `GET /api/insights/{insight_id}/llm-calls` | Model calls for an insight | |
| `GET /api/risk/outlook`, `/risk/track-record` | Score, forecast and its past accuracy | |
| `GET /api/analytics/overview` | Totals behind the charts | |
| `GET /api/audit`, `/audit/verify`, `/audit/export` | Audit trail; export as JSON lines | |
| `POST /api/eval/run` | Evaluation in a separate temporary database | Admin |
| `GET /api/eval/report` | Latest evaluation | |

**Examples**

```bash
curl http://localhost:8080/health
```

```bash
curl -X POST http://localhost:8080/api/sim/step -H 'Content-Type: application/json' -H 'X-Role: analyst' -d '{"ticks": 7}'
```

```bash
curl http://localhost:8080/api/insights
```

**Errors** use one shape: `{"error": {"code": "...", "message": "...", "details": {}}}`

| Code | HTTP |
|---|---:|
| `VALIDATION_ERROR`, `INGEST_ERROR` | 422 |
| `FORBIDDEN` | 403 |
| `NOT_FOUND`, `FEATURE_DISABLED` | 404 |
| `CONFLICT`, `END_OF_TIMELINE` | 409 |
| `PAYLOAD_TOO_LARGE` | 413 |
| `WARMING_UP` | 503 |

Limits: 5,000 records or 5 MB per JSON batch, 20 MB per CSV upload.

### Configuration

All thresholds and weights live in files, not code.

| File in `code/config/` | Contents |
|---|---|
| `rules.yaml` | Windows, link rules, weights, thresholds, safety checks, temporal settings, novel rules, response times, forecast and outlook, feature flags |
| `taxonomy.yaml` | Risk themes, failure modes and their keywords |
| `source_mappings.yaml` | How each file's columns map to the common signal |
| `severity_maps.yaml` | Severity scales and retraction rules |
| `lexicon.yaml`, `semantic_corpus.txt` | Synonyms and the fixed text corpus |
| `scenario_library.yaml` | Explanatory sequence signatures |
| `action_plans.yaml` | Playbooks per risk theme |
| `prompts/` | Versioned prompt templates |

Editing any of these changes `config_hash`.

**Environment variables** (names and safe defaults are in [`.env.example`](.env.example))

| Variable | Default | Meaning |
|---|---|---|
| `APP_PORT` | `8080` | Port the container listens on |
| `DB_PATH` | `/app/var/riskweave.db` | Database file; falls back to memory if it cannot be written |
| `DATASET_DIR` | `code/data/synthetic` | Which dataset to replay |
| `CONFIG_DIR` | `code/config` | Rules folder |
| `SIM_START`, `SIM_END`, `SIM_STEP` | `2026-09-01`, `2026-11-29`, `P1D` | Timeline |
| `AUTO_RUN_TO` | empty (`.env.example` sets Day 46) | Replay to this time after start-up |
| `LOG_LEVEL` | `INFO` | Logging level |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed browser origins |
| `LLM_PROVIDER` | `none` | `none`, `ollama`, `anthropic` or `openai` |
| `LLM_MODEL`, `LLM_BASE_URL` | empty | Set a model name your service offers |
| `LLM_API_KEY` | empty | Put a real key only in `.env` |
| `LLM_SEND_ALLOWED` | `false` | Must also be `true` before anything is sent to a model |
| `LLM_TIMEOUT_S` | `20` | Model call timeout |
| `API_KEYS` | empty | Optional `key:actor:role` list |
| `EMBEDDINGS`, `APP_ENV`, `NOTIFY_ENABLED`, `NOTIFY_WEBHOOK_URL` | | Reserved; no effect in this version (only TF-IDF is implemented) |

**Feature flags** in `rules.yaml`: `risk_outlook` and `rw_01` to `rw_05` are on; `rw_06` to `rw_17` are off.

---

## How to run

You need Docker. For local development you need Python 3.12 and Node.js 20 or newer.

### Docker (recommended)

```bash
docker build -t riskweave .
```

```bash
docker run --rm --env-file .env.example -p 8080:8080 riskweave
```

Open `http://localhost:8080`. With `.env.example`, the replay starts at **Day 46**, part-way through the story, after a
short warm-up. Press `1d` or `7d` to move forward and watch risks appear. Without the env file it starts at Day 1.

### Docker Compose

```bash
docker compose up --build
```

An optional local model server is available with `docker compose --profile ollama up`.

```mermaid
flowchart TB
    subgraph BUILD["Multi-stage Docker build"]
        N["node:20-alpine<br/>npm install, type check, Vite build"] -- "built web app" --> P["python:3.12-slim<br/>install requirements"]
    end
    P --> C["Container, non-root user<br/>uvicorn on port 8080<br/>health check on /health"]
    U(["Browser"]) -- "port 8080" --> C
    C --> V[("/app/var<br/>SQLite database")]
```

### Local, without Docker

```bash
python3.12 -m venv .venv
```

```bash
. .venv/bin/activate && pip install -r code/requirements.txt
```

```bash
(cd code/web && npm ci && npm run build)
```

```bash
DB_PATH=var/riskweave.db PYTHONPATH=code/src uvicorn riskweave.main:app --host 0.0.0.0 --port 8080
```

### Web development with live reload

The Vite development server forwards `/api` to port **8000**, so run the API there:

```bash
DB_PATH=var/riskweave.db PYTHONPATH=code/src uvicorn riskweave.main:app --reload --port 8000
```

```bash
(cd code/web && npm run dev)
```

Open `http://localhost:5173`.

### Tests, evaluation and data

Tests, inside the image with no network:

```bash
docker run --rm --network=none riskweave python -m pytest -q -p no:cacheprovider
```

Tests, locally:

```bash
python -m pytest -q -p no:cacheprovider
```

Evaluation report and baselines:

```bash
PYTHONPATH=code/src python code/scripts/run_evaluation.py --out artifacts/test-results
```

Three-seed robustness run:

```bash
PYTHONPATH=code:code/src python code/scripts/run_robustness.py
```

Regenerate dataset versions A to E and evaluate each (this rewrites the committed data):

```bash
PYTHONPATH=code:code/src python code/scripts/generate_datasets.py --evaluate
```

Validate the committed data:

```bash
PYTHONPATH=code/src python -m datagen.validate_data code/data/synthetic
```

Threshold sweep:

```bash
PYTHONPATH=code:code/src python code/scripts/calibrate.py
```

Replay another version, for example the null dataset:

```bash
DB_PATH=var/null.db DATASET_DIR=code/data/versions/D_null/synthetic PYTHONPATH=code/src uvicorn riskweave.main:app --port 8080
```

The organisers' submission check, run from the repository root:

```bash
bash .github/scripts/self-check.sh
```

Test the unchanged rules on 33 datasets they were not built on (new seeds, later starts, missing sources, renamed IDs):

```bash
PYTHONPATH=code:code/src python code/scripts/run_generalization.py
```

Replay version A the way real feeds arrive (shuffled, repeated, Excel-saved, broken, late, lost and noisier):

```bash
PYTHONPATH=code:code/src python code/scripts/run_stress.py
```

Make targets: `make data` (regenerates versions A to E), `make test`, `make run`, `make eval`, `make stress`, `make web`,
`make docker`, `make selfcheck`.

### Demonstration

Walkthrough script and video link: [`artifacts/demo/DEMO.md`](artifacts/demo/DEMO.md).

### Troubleshooting

| What you see | Cause and fix |
|---|---|
| Nothing on the Risk Radar | The replay is at an early day. Press `7d`, or start with `AUTO_RUN_TO` set |
| `WARMING_UP` (503) | The start-up replay is still running. Wait a moment |
| "Admin role required" | Resetting and evaluating need the Admin role in the role switcher |
| "Unknown X-Role: viewer" | Viewer is read-only. Switch role to act or move time |
| "Simulation has reached the end of timeline" | Reset as Admin to start again |
| Old screens after rebuilding | Hard-refresh the browser |
| Port 8080 in use | Map another port, for example `-p 8081:8080` |
| State lost after a local restart | Set `DB_PATH` to a writable file |

---

## Testing and results

### Test suite

75 tests, about 105 seconds, no internet, temporary database per test.

| Folder in `code/test/` | Tests | Covers |
|---|---:|---|
| `acceptance/` | 7 | The five scenarios, noise checks, audit |
| `api/` | 3 | End-to-end API flow, errors, health |
| `integration/` | 1 | Pipeline order |
| `unit/ingest`, `temporal`, `semantic`, `graph`, `detection` | 18 | Validation, statistics, matching, linkers, safe concurrent reads, scoring, state machine |
| `unit/explain`, `review`, `audit`, `sim`, `datagen` | 11 | Narrative and model safeguards, permissions, tamper detection, no look-ahead, determinism, data validity |
| `unit/` top level | 35 | Operational pack, risk outlook, data contracts, playbooks, guard tests, the marking rules and messy real-world input |

**Guard tests** fail the build if detection code names a dataset ID, scenario or date; if anything outside evaluation
reads the expected answers; if a secret pattern is committed; or if `.env.example` stops working as a Docker env file.

### Main benchmark, version A

| Scenario | Expected | Result | Became significant | Window | Warning before the event |
|---|---|---|---|---|---|
| SCN-1 account takeover | Emerging | **Hit** | 2026-10-18 | 10-17 to 10-23 | 7 days |
| SCN-2 capacity | Emerging | **Hit** | 2026-10-28 | 10-28 to 10-31 | 4 days |
| SCN-3 campaign | No alert | **Correct** | | 10-14 to 10-20 | |
| SCN-4 vendor | Needs investigation | **Correct** | 2026-10-18 | 10-13 to 10-22 | |
| SCN-5 duplicate debits | Novel candidate | **Hit** | 2026-11-05 | 10-28 to 11-05 | |

5 of 5 passed, noise checks 7 of 7, audit chain valid, no false alerts. In the report, "Still EMERGING on the last day replayed: 0"
counts risks still emerging on Day 90, after all have subsided.

**How a pass is decided.** A real risk passes when it first becomes `EMERGING` inside its window. The vendor story passes
on `NEEDS_INVESTIGATION`; the campaign passes by staying quiet. The duplicate-debit story passes when a novel pattern
first has at least half of its records planted for that story, inside the window (in version A, on the last day of the
window, with 12 of 15 records). False alerts count `EMERGING` and `NEEDS_INVESTIGATION` only; novel patterns are counted
separately below.

### Versions A to E, rules unchanged

| Version | Passed | False alerts | Average warning | Novel patterns (not the planted one) | Where it missed |
|---|---|---:|---:|---|---|
| A main | 5/5 | 0 | 5.5 d | 3 (2) | |
| B reseed | 5/5 | 0 | 5.5 d | 5 (4) | |
| C shifted | 4/5 | 0 | 6.0 d | 6 (5) | Capacity raised 2 days before its window |
| D null | 1/1 | 0 | | 1 (1) | Nothing reached investigation |
| E hard | 5/5 | 0 | 5.0 d | 4 (2) | |

### Robustness and baselines

| Seed | Passed | False alerts | Average warning |
|---|---|---:|---:|
| 42 | 5/5 | 0 | 5.5 d |
| 7 | 5/5 | 0 | 5.5 d |
| 123 | 5/5 | 0 | 5.5 d |

| System | SCN-1 | SCN-2 | SCN-3 | SCN-4 | SCN-5 | Passed |
|---|---|---|---|---|---|---|
| **RiskWeave** | Hit | Hit | Correct | Correct | Hit | **5/5** |
| Any KRI red | Late | Late | Correct | Missed | Missed | 1/5 |
| Any reading beyond 3 deviations | Early | Early | **False alert** | Early | Early | 0/5 |
| 3 or more incidents and issues in 7 days | Early | Hit | Correct | Missed | Early | 2/5 |

Each baseline is one untuned threshold rule, and every verdict is computed from its own alerts. For the duplicate-debit
story a baseline only has to point at an affected system, which is easier than the rule RiskWeave must meet.

### Datasets it was not built on

The unchanged rules on 33 new datasets ([`generalization.md`](artifacts/test-results/generalization.md)):

| What was changed | Datasets | Scenarios passed | False alerts |
|---|---:|---:|---:|
| New random seed | 10 | 44 of 50 | 0 |
| Risks start later | 3 | 13 of 15 | 0 |
| Half to double the noise | 3 | 15 of 15 | 0 |
| One source removed | 11 | 51 of 55 | 0 |
| Every system and control ID renamed | 1 | 5 of 5 | 0 |
| No real risk | 5 | 5 of 5 | 0 |

**Weak spot:** on 6 of 10 new seeds the account takeover is raised 3 or 4 days before its window (EARLY). The alert is
built from the takeover's own records, not the campaign's, so it is scored once, as early, and not also as a campaign
false alert (ADR-014). The low estimate clears the 0.74 bar by only 0.02 to 0.05. The rules were not retuned on these
datasets.

### Messy delivery

Version A was also replayed the way real feeds arrive ([`stress.md`](artifacts/test-results/stress.md),
`code/scripts/run_stress.py`):

| What happens to the feed | Result |
|---|---|
| Rows shuffled, every record sent twice, Excel-saved files, an extra column, other time formats | Identical to the clean run |
| 2% broken rows, 10% of records lost, 10% arriving 3 days late, all dates 52 weeks later, 3 times the background noise | 5 of 5, no false alerts |

Before this hardening, Excel-saved files stopped the app from starting, repeated broken rows crashed the replay and
a second time format silently discarded most telemetry.

### Performance

| Measure | Observed on the development machine |
|---|---|
| Full 90-day replay | About 28 to 38 seconds |
| Test suite | About 100 seconds |
| Docker image | About 825 MB |

Full reports: [`evaluation_report.md`](artifacts/test-results/evaluation_report.md),
[`generalization.md`](artifacts/test-results/generalization.md),
[`versions_report.md`](artifacts/test-results/versions_report.md),
[`robustness.md`](artifacts/test-results/robustness.md), [`baselines.md`](artifacts/test-results/baselines.md).

---

## Known limitations

**Evidence and accuracy**

- All data is synthetic. Nothing here shows how the system behaves on real bank data.
- Weights and thresholds were chosen by judgement and tuned on version A, not learned from real outcomes.
- The day a risk is raised is sensitive to noise: on 6 of 10 new random seeds the account takeover is raised early, during
  the marketing campaign.
- No scenario plants a true card-not-present fraud, defective release or DDoS risk. Only look-alike noise checks
  exercise those three, so detecting them is untested.
- No transaction or authorisation totals by channel or region are generated.
- Telemetry has a single timestamp, so late readings are not simulated.
- Business events, controls, control tests, security alerts and failure modes are fewer than the approximate sizes the
  challenge guidance suggests.

**Detection**

- Novel pattern discovery is the weakest part. Most novel patterns it raises are not the planted one (2 of 3 on version A,
  and 1 on the version with no real risk).
- For novel candidates the low and high estimates are not computed. The safety checks are shown but do not decide
  whether a novel pattern is raised.
- Text matching works on shared words and character groups. It does not understand meaning.

**Engineering**

- Identity is header-based for demonstration. There is no sign-in, TLS or rate limiting.
- Every restart replays from the first day and clears reviewer decisions and records added by hand. Only the audit
  log is kept.
- A record added between two days is linked at once and scored at the next day step, not immediately.
- One process and one SQLite file; not built for high volume or several instances.
- Response-time targets are displayed, not enforced.
- Masking does not cover names, national identity numbers or non-US phone formats.

---

## Tech stack

All open source. No paid service is needed. Full web dependency tree: `code/web/package-lock.json`.

### Languages and formats

| Technology | Used for |
|---|---|
| Python 3.12 | Backend, analytics, data generation, tests |
| TypeScript 5 | Web app |
| HTML, CSS | Web app and exported evidence packs |
| SQL (SQLite dialect) | Tables and triggers |
| YAML | Rules, taxonomy, playbooks |
| CSV | Datasets |
| JSON and JSON lines | API, stored documents, audit export |
| GraphML, Cypher | Graph export |
| Markdown, Mermaid | Documentation and diagrams |
| Bash, Make, Dockerfile | Scripts and builds |

### Backend libraries

| Library | Version used | Licence | Used for |
|---|---|---|---|
| FastAPI | 0.115.14 | MIT | HTTP API |
| Uvicorn (`standard`) | 0.32.1 | BSD | Web server |
| Pydantic | 2.9.2 | MIT | Data contracts and validation |
| pydantic-settings | 2.6.1 | MIT | Environment settings |
| SQLAlchemy | 2.0.58 | MIT | Database access |
| NetworkX | 3.4.2 | BSD | Graph, connected components, Louvain communities |
| NumPy | 2.1.3 | BSD | Numerical work |
| pandas | 2.2.3 | BSD | Telemetry and data generation |
| SciPy | 1.14.1 | BSD | Poisson, binomial, Kendall's tau, Beta, normal, Theil–Sen |
| scikit-learn | 1.5.2 | BSD | TF-IDF vectors |
| PyYAML | 6.0.4 | MIT | Configuration files |
| HTTPX | 0.27.2 | BSD-3-Clause | Optional model calls and test client |
| sse-starlette | 2.1.3 | BSD | Live updates |
| python-multipart | 0.0.34 | Apache-2.0 | File upload |
| pytest | 8.3.5 | MIT | Tests |
| pytest-timeout | 2.3.1 | MIT | Test time limit |

Python's standard library supplies `sqlite3`, `hashlib`, `asyncio`, `threading`, `zipfile` and `logging`.

### Web libraries

| Library | Version used | Licence | Used for |
|---|---|---|---|
| React, React DOM | 18.3.1 | MIT | User interface |
| React Router | 6.30.6 | MIT | Page routing |
| TanStack Query | 5.108.4 | MIT | Data fetching and caching |
| Recharts | 2.15.4 | MIT | Charts |
| Cytoscape.js | 3.35.0 | MIT | Graph drawing |
| cytoscape-dagre, dagre | 2.5.0, 0.8.5 | MIT | Graph layout |
| Lucide React | 0.468.0 | ISC | Icons |

### Build and development tools

| Tool | Version used | Licence | Used for |
|---|---|---|---|
| Vite | 6.4.6 | MIT | Web build and dev server |
| @vitejs/plugin-react | 4.7.0 | MIT | React support in Vite |
| TypeScript compiler | 5.9.3 | Apache-2.0 | Type checking |
| Tailwind CSS | 3.4.19 | MIT | Styling |
| PostCSS, Autoprefixer | 8.5.34, 10.7.1 | MIT | CSS processing |
| Type definitions (`@types/react`, `react-dom`, `cytoscape`, `dagre`) | | MIT | Types |
| Node.js | 20 in Docker | MIT | Web build |

### Data stores and infrastructure

| Technology | Role |
|---|---|
| SQLite (WAL mode) | The only database |
| NetworkX in memory | Fast graph reading |
| Docker multi-stage build | `node:20-alpine` then `python:3.12-slim` |
| Docker Compose | Local run, optional Ollama profile |
| GitHub and GitHub Actions | Repository and the organisers' self-check workflow |
| Make | Shortcuts |

### Protocols and web standards

REST over HTTP with JSON · Server-sent events · OpenAPI · Content Security Policy and related security headers · CORS

### Algorithms and techniques

| Technique | Where | Purpose |
|---|---|---|
| Median and median absolute deviation | `temporal/baseline.py` | Robust "normal" |
| CUSUM change detection | `temporal/episodes.py` | Small sustained shifts |
| Poisson upper-tail test | `temporal/bursts.py` | Bursts of alerts and complaints |
| Poisson rate-ratio (binomial) test | `temporal/trend.py` | Rising frequency |
| Mann–Kendall trend | `temporal/trend.py` | Rising severity |
| Exponential age decay | `detection/evidence.py` | Old evidence fades |
| TF-IDF and cosine similarity | `semantic/` | Text matching |
| Noisy-OR combination | `graph/linkers/graph_path.py` | Several reasons for one link |
| Best-path search with a priority queue | `graph/paths.py` | Multi-step relevance |
| Connected components, Jaccard overlap | `detection/hypotheses.py` | Grouping and identity |
| Additive log-odds scoring | `detection/scoring.py` | Transparent score |
| Sensitivity bounds | `detection/uncertainty.py` | Low and high estimates |
| Beta posterior interval | `detection/uncertainty.py` | 80% range |
| Hysteresis state machine | `detection/state_machine.py` | No flickering |
| Louvain community detection | `detection/novel.py` | Unlisted patterns |
| Longest common subsequence | `detection/scenario_match.py` | Signature matching |
| Theil–Sen regression | `detection/forecast.py`, `explain/outlook.py` | Robust trend |
| Leave-one-out analysis | `explain/sensitivity.py` | What the score depends on |
| SHA-256 hash chain | `audit/` | Tamper evidence |
| Luhn checksum | `ingest/pii.py` | Recognising card numbers |

`temporal/` also contains EWMA and lead–lag functions that the daily pipeline does not call.

### Optional external services

Ollama (local), the Anthropic API, or any OpenAI-compatible API. All are off by default.

---

## Security

| Area | What is in place |
|---|---|
| Secrets | None committed. `.env.example` lists names; real keys go in `.env`, which is ignored. Configured secrets are redacted from logs |
| Data | Synthetic only. Documentation IP ranges and private-use network numbers. Masking at ingest (see [Ingestion](#ingestion)) |
| Language model | Off by default; needs a provider **and** `LLM_SEND_ALLOWED=true`; input cleaned and output validated |
| Input handling | ID format checks, size limits, strict data models, bound SQL parameters |
| Browser | Content Security Policy, `nosniff`, referrer policy, CORS allow-list; no raw HTML injection in the web app |
| Exports | Dynamic text is escaped; no scripts in exported pages |
| Permissions | Role checks per action, four-eyes on escalation approval, version locking |
| Integrity | Hash-chained audit log, update and delete triggers, verification endpoint |
| Container | Runs as a non-root user |

**Not production security:** roles come from request headers, which anyone can set. Use single sign-on, TLS, a secrets
vault and rate limiting before real use.

---

## Repository map

```text
.
├── Dockerfile, docker-compose.yml, Makefile, pytest.ini, .env.example
├── README.md
├── PLAN.md, AGENTS.md, CLAUDE.md, PROMPTS.md   build specification and coding-agent guides
├── code/
│   ├── requirements.txt
│   ├── config/                rules, taxonomy, mappings, playbooks, prompts
│   ├── data/
│   │   ├── synthetic/         version A (detector input)
│   │   ├── evaluation/        expected answers, never read by the detector
│   │   └── versions/          versions B to E
│   ├── src/
│   │   ├── datagen/           data generator, scenarios, validator
│   │   └── riskweave/         application (see the module table above)
│   ├── scripts/               evaluation, robustness, datasets, calibration
│   ├── test/                  unit, integration, api, acceptance
│   └── web/                   React app
├── artifacts/
│   ├── arch/                  architecture and data-flow diagrams
│   ├── demo/                  demo script and video link
│   └── test-results/          evaluation reports
└── docs/                      project documentation
```

---

## Roadmap

| Phase | Goal | Indicative length |
|---|---|---|
| 0. Prototype (this) | Prove detection, explanation and human review on synthetic data | Hackathon |
| 1. Pilot on real feeds | Shadow mode on one domain with read-only feeds; backtest and calibrate | 8 to 12 weeks |
| 2. Controlled production | Analysts work from it; single sign-on, managed database, workflow integration | 3 to 6 months |
| 3. Scale out | More domains, streaming ingestion, feedback from decisions | 6 to 12 months |

Details and risks: [`docs/ROADMAP.md`](docs/ROADMAP.md).

---

## Documentation

**Start here:** [`docs/how-it-works/`](docs/how-it-works/README.md) explains every part, page by page, with an API, settings and
code reference generated from the code.

| Document | Contents |
|---|---|
| [`docs/UNDERSTAND.md`](docs/UNDERSTAND.md) | Plain-language explanation of how it works and why |
| [`docs/TWO_PAGE_SUMMARY.md`](docs/TWO_PAGE_SUMMARY.md) | Business value, risks and next steps |
| [`docs/AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md`](docs/AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md) | Models, prompts, rules and safeguards |
| [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) | Every data file and column |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Design decisions and why |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Path to production |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | Build status and handoff notes |
| [`artifacts/arch/ARCHITECTURE.md`](artifacts/arch/ARCHITECTURE.md) | Architecture notes |
| [`artifacts/demo/DEMO.md`](artifacts/demo/DEMO.md) | Demonstration walkthrough |

---

## Glossary

| Term | Meaning |
|---|---|
| Signal | One item of information: an incident, a complaint, an episode |
| KRI | Key Risk Indicator, a number watched for warning signs |
| ORE | Operational Risk Event, a recorded loss or near miss |
| Control | A safeguard that prevents or detects a risk |
| Failure mode | A known way things go wrong |
| Hypothesis | "This risk may be developing here", scored every day |
| Insight | A hypothesis strong enough to show to a person |
| Counter-evidence | Information suggesting an innocent explanation |
| Tick | One simulated day of processing |
| MAD | Median absolute deviation, a measure of spread that outliers do not distort |
| CUSUM | Running sum that detects small, persistent shifts |
| Log-odds | A scale on which independent pieces of evidence add up |
| Hysteresis | Different rules for entering and leaving a state |
| Brier score | Error of a probability forecast; lower is better |

---

## Team

Team **T18**, Wells Fargo Code"IT"On 2026, UC04 *Temporal Emergence: Detecting Risk Signals That Develop Over Time*.

- [Lomada-Sahithi](https://github.com/Lomada-Sahithi)
- [hasiniginikunta](https://github.com/hasiniginikunta)
- [agamsinghsaluja](https://github.com/agamsinghsaluja)
- [MrinallSamal-byte](https://github.com/MrinallSamal-byte)
- [Poorva77](https://github.com/Poorva77)
