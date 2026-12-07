# 2. Data

[Index](README.md) · [Next: ingestion and cleaning](03-ingestion-and-cleaning.md)

All data is invented and describes a fictional bank, **Meridian Digital Bank**. No real customer, account or company
data is used. Column lists are in [DATA_DICTIONARY.md](../DATA_DICTIONARY.md).

## What there is

**Reference data** (`code/data/synthetic/reference/`, 12 files): 11 applications, 6 business processes, 4 vendors,
7 teams, 9 controls, 7 key risk indicators, 5 risk themes, 6 known failure modes, metric definitions, and who depends on
whom.

**Signals** (`code/data/synthetic/signals/`, 11 files):

| Source type | File | System it stands for |
|---|---|---|
| Telemetry (hourly readings) | `telemetry_hourly.csv` | Monitoring |
| Incidents | `incidents.csv` | IT service management |
| Changes | `change_events.csv` | IT service management |
| Issues | `issues.csv` | Risk and compliance |
| Operational risk events (losses) | `operational_risk_events.csv` | Risk and compliance |
| Control tests | `control_tests.csv` | Risk and compliance |
| Key risk indicators | `kri_observations.csv` | Risk and compliance |
| Defects | `defects.csv` | Development tracking |
| Security alerts | `security_alerts.csv` | Security monitoring |
| Complaints | `customer_complaints.csv` | Customer system |
| Business events (campaigns, vendor notices) | `business_events.csv` | Operations |

Most files carry two times: when something happened and when it was **reported**. The system may use a record only from
the reported time. Telemetry has one time.

## How it is made

`code/src/datagen/` writes everything in this order:

1. Build the bank (`reference.py`).
2. Write normal life: readings that follow the time of day and are quieter at weekends, plus everyday records
   (`baseline.py`).
3. Plant five stories (`scenarios/`).
4. Add seven false leads that must stay quiet (`noise.py`).
5. Add imperfections: late reports, missing hours, a contradicting vendor notice, mislabelled records.
6. Write the records and, **separately**, an answer sheet in `code/data/evaluation/` that the application never reads
   (`writer.py`). A test fails if anything outside evaluation reads it.

## The five stories

| Story | What is planted | Right answer |
|---|---|---|
| 1. Account takeover | A release leaves the device ID empty, a fraud rule passes it, logins are attacked, losses follow | Raise it before the loss |
| 2. Capacity exhaustion | A database pool is cut, timeouts climb, a short recovery, then an outage | Raise it before the outage |
| 3. Cashback campaign | More traffic and complaints while systems stay healthy | Stay quiet |
| 4. Tokenisation vendor | A late incident, missing readings, a notice saying all is well | Ask for investigation |
| 5. Duplicate debits | A broken retry safeguard posts payments twice; no known risk type covers it | Flag a new pattern |

False leads include a family member's transfer, a blocked bot flood, a one-hour spike, retracted complaints and a
security feed that goes silent for ten hours.

## Timeline and versions

90 days, 2026-09-01 to 2026-11-29. Days 1 to 34 are normal, risks build from day 35, and the end is a quiet tail.
Version A has about 113,900 rows, almost all hourly readings.

| Version | What differs | Purpose |
|---|---|---|
| A | The main data | The only one used to build and tune |
| B | New random noise | Does it still work? |
| C | The two real risks start 2 weeks later, duplicate debits 1 week later | Does timing matter? |
| D | No real risk | Does it stay quiet? |
| E | Security alerts removed, noisier | Does it cope with less evidence? |

The same seed writes the same files byte for byte. Regenerate with `make data`.

## Checking the data

`python -m datagen.validate_data code/data/synthetic` runs nine checks. Two of them still use dates from an older
70-day version of the data.
