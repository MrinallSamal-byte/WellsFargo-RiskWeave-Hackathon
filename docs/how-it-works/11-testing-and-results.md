# 11. Testing and results

[Index](README.md) · [Next: limits and words](12-limits-and-glossary.md)

## Tests

75 tests, run offline with a temporary database each, about 105 seconds: `make test`.

| Folder in `code/test/` | Tests | Covers |
|---|---:|---|
| `acceptance/` | 7 | The five stories, false leads, audit |
| `api/` | 3 | End-to-end API, errors, health |
| `integration/` | 1 | Pipeline order |
| `unit/ingest`, `temporal`, `semantic`, `graph`, `detection` | 18 | Validation, statistics, matching, linking, concurrency, scoring, states |
| `unit/explain`, `review`, `audit`, `sim`, `datagen` | 11 | Model safeguards, permissions, tamper detection, no look-ahead, determinism, data validity |
| `unit/` top level | 35 | Advisory features, contracts, guard tests, marking rules, messy input |

Guard tests fail if detection code names a dataset ID, story or date, if anything outside evaluation reads the answers,
or if a secret pattern is committed.

## How a story is marked

| Story kind | Passes when |
|---|---|
| Real risk | It first becomes Emerging inside its window. Earlier is "early", later "late" |
| Decoy | Nothing is raised for it |
| Ambiguous | It is Needs investigation, not Emerging |
| Novel | A new pattern appears in the window with at least half of its records planted for that story |

A **false alert** is an Emerging or Needs-investigation insight that belongs to no story. New patterns are counted
separately, not as false alerts.

## Results on the five data versions

| Version | Passed | False alerts | Mean warning (days) | New patterns raised (not the planted one) |
|---|---|---:|---:|---|
| A main | 5/5 | 0 | 5.5 | 3 (2) |
| B new noise | 5/5 | 0 | 5.5 | 5 (4) |
| C later start | 4/5 | 0 | 6.0 | 6 (5) |
| D no risk | 1/1 | 0 | | 1 (1) |
| E harder | 5/5 | 0 | 5.0 | 4 (2) |

Simple threshold alerts on version A: any red indicator 1/5, any reading beyond 3 deviations 0/5, three or more incidents
and issues in a week 2/5.

## On data it was not built on

33 further datasets, same rules ([report](../../artifacts/test-results/generalization.md),
`code/scripts/run_generalization.py`):

| Changed | Datasets | Stories passed | False alerts |
|---|---:|---:|---:|
| Random seed | 10 | 44 of 50 | 0 |
| Risks start later | 3 | 13 of 15 | 0 |
| Noise level | 3 | 15 of 15 | 0 |
| One source removed | 11 | 51 of 55 | 0 |
| Every ID renamed | 1 | 5 of 5 | 0 |
| No real risk | 5 | 5 of 5 | 0 |

**Weak spots:** on 6 of 10 seeds the account takeover is raised 3 or 4 days before its window (EARLY). The low estimate
clears the 0.74 line by only 0.02 to 0.05. Those alerts are built from the account-takeover story's own records (5 of 6
on seed 1, none from the campaign), so since ADR-014 they are judged once, as SCN-1 EARLY, and no longer also as a
campaign false alert. The vendor case is missed in 4 of the 11 runs with a source removed (telemetry, incidents, KRIs or
issues): with one kind of evidence gone it does not reach "needs investigation". The rules were not retuned to hide
either.

## On messy delivery

([report](../../artifacts/test-results/stress.md), `code/scripts/run_stress.py`)

| What happens to the feed | Result |
|---|---|
| Shuffled rows, everything sent twice, Excel files, an extra column, other time formats | Identical to the clean run |
| 2% broken rows, 10% lost, 10% three days late, a year later, 3× background noise | 5 of 5, no false alerts |

## Reports

`artifacts/test-results/`: `evaluation_report.md`, `versions_report.md`, `robustness.md`, `baselines.md`,
`generalization.md`, `stress.md`.

## What these results do not show

Every dataset comes from the same generator, written by the same team as the detector. This shows the system does what
it was designed to do and how it copes with variation. It is **not** evidence of accuracy on real bank data. A full
replay takes about 30 to 45 seconds.
