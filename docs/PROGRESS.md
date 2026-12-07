# RiskWeave Build Progress

## Milestones (PLAN.md §29.2)
| Milestone | Status | Notes |
|---|---|---|
| M0 Skeleton & contracts | done | Directory tree, pydantic models, settings, FastAPI /health, guard tests |
| M1 Data + ingest + sim + temporal + graph base | done | Synthetic generator, validator, SQLite WAL schema, ingestion, sim clock, temporal analytics |
| M2 End-to-end detection | done | Semantic + path + temporal linkers, features/scoring/gates/state machine, insight builder, T-ACC-01/03 |
| M3 Ambiguity + explainability + governance | done | ExplainedBy/Contradiction, uncertainty bounds, T-ACC-04, SHA-256 audit hash chain triggers, review actions |
| M4 P1 features & UI | done | SCN-2, SCN-5, Louvain novel discovery (T-ACC-05), RW-01..05 operational pack, React UI, evaluation + baselines |
| M5 Hardening & docs | done | Multi-seed robustness checks, README, TWO_PAGE_SUMMARY, arch PNG/SVG diagrams, AI docs, full offline tests |

## Requirements Traceability (PLAN.md §2 & §36.1 RW-01..05)
| ID | Owner | Status | Tests | Notes |
|---|---|---|---|---|
| REQ-01 | A5 | done | T-ACC-01, T-ACC-02 | True emergence detection (`SCN-1`, `SCN-2`) |
| REQ-02 | A4/A5 | done | T-ACC-03, T-ACC-06 | Restraint on campaign decoy & noise (`0` false alerts) |
| REQ-03 | A5 | done | T-ACC-04 | Ambiguity -> `NEEDS_INVESTIGATION` (`SCN-4`) |
| REQ-04 | A5 | done | T-ACC-05 | Novel pattern discovery (`SCN-5`, Louvain modularity) |
| REQ-05 | A2 | done | T-SIM-01..03, T-ING-* | Bitemporal ingestion, sim clock & determinism hash |
| REQ-06 | A2 | done | T-ING-02 | All 11 source types + derived episodes |
| REQ-07 | A4 | done | T-KG-* | Temporal Knowledge Graph (`as_of`, SQLite + NetworkX) |
| REQ-08 | A4/A3 | done | T-SEM-*, T-KG-05, T-TMP-* | Semantic TF-IDF + graph + temporal analytics |
| REQ-09 | A5 | done | T-DET-* | Accumulation, persistence, trend features |
| REQ-10 | A6 | done | T-EXP-01 | Insight JSON contract (`extra="forbid"`) |
| REQ-11 | A5/A9 | done | T-ACC-01..05 | Detection within window (`5/5` passed) |
| REQ-12 | A5 | done | T-ACC-03, T-DET-07 | Gates `G1..G6` + counter-evidence + hysteresis |
| REQ-13 | A6/A8 | done | T-EXP-02, T-EXP-03 | Timeline + graph path + LOO sensitivity |
| REQ-14 | A7 | done | T-AUD-* | Tamper-evident SHA-256 audit trail + triggers |
| REQ-15 | A7 | done | T-REV-* | Human-in-the-loop workflow & RBAC four-eyes |
| REQ-16 | A6 | done | T-LLM-* | Explainable AI + prompt-injection shield + validator |
| REQ-17 | A1/A9 | done | T-DATA-01..05 | Synthetic data only, PII masking, zero leakage guards |
| REQ-18 | A9 | done | T-ACC-* | Evaluation report, B1..B3 baselines, multi-seed robustness |
| REQ-19 | A10 | done | checklist §30 | Submission README, arch PNG/SVG, two-page summary |
| REQ-20 | A0/A10 | done | self-check, api | Dockerfile multi-stage build, `0.0.0.0:8080`, `/health`, React SPA, offline tests |
| RW-01..05 | A3..A8 | done | T-RW-01..05 | Blast radius, Theil-Sen trajectory, Control advisor & assurance, HTML/ZIP export, Data health monitor |

## Handoff: UI readability pass (2026-12-05, ADR-007)
- Changed only `code/web/src`: new `components/plain.ts`, `visuals.tsx`, `graphGroup.ts`; reworked Risk Radar, insight header, graph views.
- 54 tests pass locally; `docker build` and the offline in-container tests pass; screens checked at days 0, 46 and 70.
- Open: `/api/meta` can return 500 while a replay is running (graph changes during `stats()`); DEMO.md labels now read "What we suspect" / "Evidence found".

## Handoff: score, charts and interface (2026-12-05, ADR-008 to ADR-010)
- Added advisory risk score/forecast, chart summaries on every page, a register-style redesign, and fixed the replay 500 and the audit ordering.
- GitHub `main` was reset to the organiser commit at the user's request and pushed again later the same day.
- Open: ingest/review writes do not take the replay lock; day 70 shows four novel patterns where the plan has one novel scenario (not investigated).

### Handoff: known gaps documented (2026-12-05)
- Added four gaps to the limitations in the evaluation report (and its generator), UNDERSTAND.md §13 and TWO_PAGE_SUMMARY.md §4: three untested failure modes, no channel/region transaction aggregates, single telemetry timestamp, some volumes below suggested sizes.
- Data, rules and detection unchanged; regenerated report differs only by those lines; 61 tests pass.
- Pushed to GitHub `main` later the same day; the organisers' self-check passed there.

### Handoff: documents brought in line with the code (2026-12-05)
- Corrected claims about masking, EWMA and lead-lag use, unused prompts, model retries, roles, timeline length, telemetry timestamps and four-eyes wording.
- Documents, architecture picture and three screen texts only; no rules, data or detection changes. 61 tests pass; web build passes.
- Open then: slide deck, demo video link, team roles. `make data` still rebuilds the old 70-day dataset.

### Handoff: slide deck and simpler architecture picture (2026-12-05)
- Drafted `docs/CodeItOn_LT_Demo_UC04_Team18_2026.pptx` from the organisers' template; guidance slide removed.
- Replaced the architecture picture with a five-step version and put it at the top of the README's Architecture section.
- Open: review the deck (presenter names, AI usage figures), demo video link, team roles.

## 2026-12-06 early hours: dashboard, responsive screens, evaluation attribution
- **Done:** Dashboard landing page at `/` (Risk Radar moved to `/radar`); responsive shell with a header toggle to collapse or expand the sidebar; day counter fixed; record titles use names; next steps grouped; Evaluation empty state explains what to do. Harness no longer double-counts an early true alert as a decoy false alert (ADR-014): generalisation now 133 of 145 with 0 false alerts across 33 unseen datasets; version A unchanged (5/5, 0 false alerts, same determinism hash). Validator reads the SCN-1 window from expected outcomes. Deck refreshed on the organisers' template with six Q&A backup slides.
- **Checked:** 75 tests pass; organisers' self-check passes on a clean copy (only the demo link is missing); pages checked at 375, 768, 1366 and 1440 px.
- **Open:** demo video link in `artifacts/demo/DEMO.md`; nothing committed or pushed; in-memory DB fallback and sparse-feed cadence noted in ADR-014.

## 2026-12-06 about 02:45: usability pass (ADR-015)
- **Done:** a notice with a Review link when a risk is raised; readable Signals list with set-aside filter, risk links and URL filters; keyboard-reachable rows; AA contrast and 11 px minimum text; phone Ask button; Audit scoped to the current replay; Evaluation shows committed results; Risk Radar filters in the URL; first-visit guide; previous/next on the review page; readable dates; split bundles; sparse-feed cadence on Data Health.
- **Checked:** pages at 375 and 1440 px with no sideways scrolling; notices fire on the raise day; version A unchanged.
