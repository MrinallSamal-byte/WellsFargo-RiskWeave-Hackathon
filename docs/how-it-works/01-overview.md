# 1. Overview

[Index](README.md) · [Next: data](02-data.md)

## The problem

Operational risk rarely arrives as one loud event. A few failed logins, a late control test, two complaints and a defect
each look harmless. Together, over weeks, they can mean something is about to go wrong. RiskWeave looks for that
build-up and must do four things:

1. Raise a real developing risk inside its time window.
2. Stay quiet on activity that only looks similar.
3. Say "needs investigation" when evidence is incomplete, late or contradictory.
4. Point out patterns that match no known risk type.

## One simulated day

The system moves through a timeline one day at a time (a **tick**). `code/src/riskweave/pipeline.py` runs these steps in
one database transaction:

```mermaid
flowchart LR
  A[Records reported by today] --> B[Ingest and clean]
  B --> C[Change over time:<br/>episodes, bursts, gaps]
  C --> D[Knowledge graph:<br/>link records]
  D --> E[Score, check, set state,<br/>find new patterns]
  E --> F[Build or update<br/>the explanation]
  F --> G[Audit entry,<br/>live update to screens]
  G --> H[A person reviews]
```

| Step | Code | Page |
|---|---|---|
| Release records due by today | `ingest/loader.py` | [3](03-ingestion-and-cleaning.md) |
| Ingest and clean | `ingest/` | [3](03-ingestion-and-cleaning.md) |
| Change over time | `temporal/` | [4](04-change-over-time.md) |
| Link into the graph | `graph/`, `semantic/` | [5](05-knowledge-graph.md) |
| Score and decide state | `detection/` | [6](06-scoring-and-decisions.md) |
| Explain | `explain/` | [7](07-explanations-and-advice.md) |
| Review and audit | `review/`, `audit/` | [8](08-review-and-audit.md) |

## Four rules the whole design keeps

| Rule | What it means in practice |
|---|---|
| No looking ahead | At day *t* only records with `available_at <= t` exist for the system, although the files hold later ones |
| Same input, same answer | Pipeline logic uses simulated time, seeded randomness and sorted iteration. A hash confirms two runs match |
| People decide | The system only recommends. Escalated, dismissed and confirmed come from a person's action |
| A language model never decides | It may rewrite summary text, is off by default, and is checked before use |

## The parts

| Part | Technology |
|---|---|
| Server | Python 3.12, FastAPI, Pydantic |
| Storage | SQLite, one file |
| Graph | NetworkX in memory, rows in SQLite |
| Text matching | TF-IDF from scikit-learn; no downloaded model |
| Web app | React, TypeScript, Vite, Tailwind, Cytoscape, Recharts |
| Packaging | One Docker image, one process, port 8080 |

Diagrams: [architecture](../../artifacts/arch/architecture.png), [data](../../artifacts/arch/data-generation.png).
