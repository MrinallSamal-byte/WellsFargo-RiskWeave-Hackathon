# RiskWeave: roadmap to production

RiskWeave today is a working, deterministic prototype that runs on synthetic data in one container. The plan
below takes it to a governed production service in four phases. Each phase ends with a go/no-go review by the risk
owners. Detection logic changes only through the governed config path (rules, thresholds and playbooks in
`code/config/`, versioned by `config_hash`).

| Phase | Goal | Indicative duration | Exit criteria |
|---|---|---|---|
| 0. Prototype (done) | Prove temporal emergence detection, explainability and human review on synthetic data | Hackathon | 5/5 scenarios on the primary benchmark, 0 false alerts, audit chain valid, 6-dataset suite generated |
| 1. Pilot on real feeds | Shadow-mode on one domain (e.g. digital payments fraud) with read-only feeds | 8–12 weeks | 3 months of backtesting, precision/lead time agreed with the first line, no PII leaves the boundary |
| 2. Controlled production | Analysts work from RiskWeave for one domain; alerts still double-checked | 3–6 months | SLA adherence, reviewer agreement rate, documented model-risk validation |
| 3. Scale out | More domains (cyber, technology resilience, third party), more users, streaming ingestion | 6–12 months | Per-domain calibration, capacity tests, operating model in place |

## Phase 1: pilot on real feeds

**Data and integration**
- Replace CSV replay with connectors: incident and change (ITSM), GRC (issues, OREs, control tests, KRIs), SIEM alerts,
  complaints (CRM) and APM/observability telemetry. Keep the bitemporal `event_time` / `available_at` model.
- Map real identifiers to the knowledge graph through the CMDB and the risk taxonomy; route unresolved entities to the
  existing quarantine and `UNRESOLVED_ENTITY` uncertainty path.
- Data contracts and freshness SLOs per feed. The Data Health page becomes the feed SLO dashboard.

**Calibration and validation**
- Backtest on 12+ months of history with `code/scripts/calibrate.py`; tune weights and thresholds per domain.
- Extend the multi-dataset suite (`code/scripts/generate_datasets.py`) into a regression gate: every rules change is
  replayed on all datasets and must not reduce detection or raise false alerts beyond agreed limits.
- Independent model-risk review (SR 11-7 style): documentation, conceptual soundness, outcomes analysis, ongoing monitoring.

**Security and privacy**
- Replace header-based demo identities with enterprise SSO (OIDC/SAML) and role mapping from the IAM directory.
- Secrets from a vault; TLS everywhere; PII masking at ingest stays mandatory; data residency review.

## Phase 2: controlled production

**Platform**
- Move from SQLite to managed PostgreSQL (the audit hash chain and immutability triggers port directly), or a graph
  store such as Neo4j for large knowledge graphs. The Cypher export already exists.
- Split the single process into an ingestion worker, a scoring worker (daily or hourly ticks) and a stateless API
  behind a load balancer. Kubernetes with blue/green deploys.
- Observability: structured logs, metrics (tick duration, insights per state, review SLA breaches) and tracing.

**Workflow**
- Turn on the feature-flagged workflow items (`RW-06`–`RW-17`): ticket webhooks (ServiceNow/Jira), SLA notification
  outbox, governed proposals for rule and threshold changes with four-eyes approval.
- Wire category action plans (`code/config/action_plans.yaml`) to owners' queues; track time to acknowledge and to
  disposition against the SLAs on the Human oversight page.

**Assistant**
- The in-app assistant is deterministic and grounded today. An optional LLM can rephrase answers only after the same
  citation and number validation used for narratives. It never decides, scores or changes state.

## Phase 3: scale out

- Streaming ingestion (Kafka) with incremental scoring instead of daily batch ticks.
- Per-domain taxonomies and playbooks for cybersecurity and technology resilience; shared entities across domains so
  cross-domain patterns (for example a vendor outage that drives fraud) stay visible.
- Feedback loop: confirmed and dismissed insights become labelled outcomes for periodic recalibration, under change control.
- Novel-pattern pipeline: reviewed novel clusters become proposed failure modes in the taxonomy.

## Key risks and mitigations

| Risk | Mitigation |
|---|---|
| Alert fatigue on real data | Gates G1–G6, hysteresis, benign-explanation discounting; per-domain calibration in the pilot |
| Over-reliance on the tool | States are recommendations; confirm needs a reviewer; every decision needs a note and is audited |
| Data quality and late feeds | Bitemporal model, feed-silence monitoring, uncertainty bounds instead of silent assumptions |
| Model drift | Scheduled backtests on the dataset suite and live outcomes; config-hash versioning of every rule |
| Privacy | Masking at ingest, LLM off by default, no PII sent to external services |
