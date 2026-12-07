# RiskWeave Architecture Overview

![RiskWeave architecture](architecture.png)

## The picture and the code

| Step in the picture | Where it lives (`code/src/riskweave/` unless shown) |
|---|---|
| 1 Collect and clean | `sim/`, `ingest/` |
| 2 Spot change over time | `temporal/` |
| 3 Connect the records | `graph/`, `semantic/` |
| 4 Detect | `detection/` |
| 5 Explain | `explain/`, `llm/` (optional) |
| 6 Show | `api/`, `main.py`, `code/web/` |
| 7 A person decides | `review/` |
| Behind the steps | `code/config/`, `sim/`, `db/`, `audit/`, `evaluation/` |

## How the data is made and used

![How the synthetic data is made and used](data-generation.png)

The generator is `code/src/datagen/`, the five versions come from `code/scripts/generate_datasets.py`, the file checker
is `datagen/validate_data.py`, and the marking is `code/src/riskweave/evaluation/`.

## Layered Architecture (`code/src/riskweave/`)

1. **Simulated Arrival & Bitemporal Replay (`sim/`)**
   - `SimClock`: one tick a day over 90 simulated days, `2026-09-01` to `2026-11-29` (`SIM_START`, `SIM_END`).
   - `SimRunner`: thread-safe lock coordinator wrapping each tick inside a single SQLite `transaction()`, guaranteeing strict `available_at <= sim_now` isolation (zero future look-ahead leakage).

2. **Ingestion, Validation & Privacy Shield (`ingest/`)**
   - `ArrivalQueue` + `IngestService` normalize 10 discrete CSV/API streams + hourly telemetry CSVs into canonical `Signal` and `TimeseriesPoint` models.
   - Schema validation quarantines malformed records; masking of emails, US-format phone numbers, IBANs, card numbers and non-documentation IPv4 addresses protects PII; deduplication detects exact checksum repeats, higher-version amendments/retractions, near-duplicate complaints, and `LATE_ARRIVAL` (> 48h delay) items.

3. **Temporal Analytics Engine (`temporal/`)**
   - Vectorized/bisect-cached 14-day rolling median + MAD baselines (`min_mad` protected).
   - One-sided CUSUM on direction-adjusted daily z-scores, with persistence and sustained-hours rules, merging multi-day `ANOMALY_EPISODE`s with reopening recurrence tracking.
   - Poisson daily rate burst detector for discrete alerts/complaints (`BURST_EPISODE`), consecutive hourly missing-point `DataGap` detector, Mann-Kendall severity trend, and Poisson rate-ratio test. (EWMA and lead-lag functions exist but the pipeline does not call them.)

4. **Semantic Matcher (`semantic/`)**
   - Deterministic dual TF-IDF embedder (`word (1,2)` 60% + `char_wb (3,5)` 40%) fitted once on taxonomy profiles, controls, lexicon synonyms, and fixed banking corpus (never on synthetic test records).

5. **Bitemporal Knowledge Graph (`graph/`)**
   - Dual-backed NetworkX `MultiDiGraph` + versioned SQLite `kg_node`/`kg_edge` tables (`valid_from`, `valid_to`, `as_of(t)` time-travel).
   - 8 sequential linkers (`Explicit`, `EntityInference`, `Semantic`, `GraphPath`, `Temporal`, `ExplainedBy`, `Contradiction`, `Remediation`) fusing multi-modal `INDICATES` confidence via noisy-OR.

6. **Emergence & Novelty Detection (`detection/`)**
   - Connected-component scope clustering (`hypotheses.py`), 8 normalized features minus counter-evidence, calibrated log-odds scoring, optimistic/pessimistic uncertainty bounds (`DATA_GAP`, `LATE_ARRIVAL`, `CONTRADICTION`, `UNRESOLVED_ENTITY`), hard gates `G1..G6`, hysteresis state machine, and seeded Louvain `NovelDiscovery`.

7. **Explainability, Optional LLM, Governance & API (`explain/`, `llm/`, `review/`, `audit/`, `api/`)**
   - `InsightBuilder` computes Leave-One-Out sensitivity, shortest reasoning paths, timeline payloads, and deterministic template narratives (`narrative_template.py`).
   - Optional LLM adapter sanitizes untrusted text with `<record>` wrappers and enforces strict `[SIG-...]` citation, numeric grounding, and forbidden autonomous-phrase validation before saving.
   - Hash-chained append-only `audit_log` with SQLite immutability triggers (`audit/verify.py`) and a human review workflow with role checks (demonstration header identity) and a four-eyes check on escalation approval (`review/service.py`).
   - React 18 + Vite + TypeScript + Recharts + Cytoscape workbench served directly by FastAPI.
