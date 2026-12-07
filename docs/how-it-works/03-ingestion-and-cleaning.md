# 3. Ingestion and cleaning

[Index](README.md) · [Next: change over time](04-change-over-time.md)

Code: `code/src/riskweave/ingest/`. Settings: `code/config/source_mappings.yaml`, `severity_maps.yaml`.

## Ways in

| Way | Behaviour |
|---|---|
| The data files | Queued by reported time and released day by day |
| `POST /api/ingest/records` | JSON records. Stored and linked at once, **scored at the next day step** |
| `POST /api/ingest/records` with `process_now: false` | Joins the queue for the next day step |
| `POST /api/ingest/upload` | CSV file, same behaviour as the first API row |

Scoring waits for the next day because persistence and stability counters count days; scoring one day twice would let an
upload advance them. Live writes run under the same lock as the replay.

Limits: 5,000 records or 5 MB per JSON call; 50,000 rows or 20 MB per CSV.

## Steps for each record

1. **One shape.** Each source's columns are mapped to common fields: ID, version, event time, reported time, title,
   text, severity, status, systems named, numbers.
2. **Hide personal data.** Email addresses, US-format phone numbers, IBANs, card numbers that pass the Luhn check and
   IP addresses outside the documentation ranges are replaced. Names and street addresses are **not** detected.
3. **Validate.** Anything that cannot be trusted is set aside (*quarantined*) with a reason.
4. **Flag** what is doubtful but usable.
5. **Version and de-duplicate.**
6. **Store**, and write an audit entry.

## Set aside (never scored)

| Reason | Meaning |
|---|---|
| `MISSING_ID` | No record ID |
| `UNPARSEABLE_EVENT_TIME`, `UNPARSEABLE_AVAILABLE_AT` | A time that cannot be read |
| `FUTURE_EVENT`, `EVENT_AFTER_SIM_END` | Dated in the future or after the timeline |
| `EVENT_AFTER_AVAILABLE_AT` | Reported more than a day before it happened (planned changes excepted) |
| `NON_NUMERIC_METRIC`, `INVALID_METRIC_NAN_INF` | A number that is not a number |
| `PAYLOAD_TOO_LARGE` | Over 64 KB |
| `MALFORMED_ROW_EXTRA_CELLS` | A CSV row with more cells than headings, usually bad quoting |
| `PROCESSING_ERROR` | The record raised an error; the rest of the batch continues |
| `INVALID_TIMESTAMP`, `MISSING_TELEMETRY_KEY`, `INVALID_NUMERIC_VALUE` | The same checks for readings |

See them on the Signals screen or at `GET /api/ingest/quarantine`. A corrected resend of a set-aside record is accepted.

## Flagged (kept and labelled)

`LATE_ARRIVAL` (over 48 hours late), `UNRESOLVED_ENTITY` (names an unknown system), `NAIVE_TIMESTAMP` (no time zone,
read as UTC), `CLOCK_SKEW_CLAMPED` (under 10 minutes), `BACKDATED`, `NEGATIVE_LOSS_CLAMPED`, `EMPTY_TEXT`,
`UNKNOWN_SEVERITY`, `PII_MASKED`, `NEAR_DUPLICATE_COMPLAINT`.

## Severity on one scale (0 to 1)

| Source | Highest | Middle | Lowest |
|---|---|---|---|
| Incident | Sev1 1.0 | Sev2 0.75, Sev3 0.50 | Sev4 0.25 |
| Issue | Critical 1.0 | High 0.75, Medium 0.50 | Low 0.25 |
| Defect | P1 0.90 | P2 0.65, P3 0.40 | P4 0.20 |
| Security alert | Critical 1.0 | High 0.75, Medium 0.45 | Low 0.20 |
| Control test | Ineffective 0.90 | Partly effective 0.60, Not tested 0.30 | Effective 0.0 |
| Risk indicator | Red 0.90 | Amber 0.50 | Green 0.10 |
| Change | High 0.60 | Medium 0.35 | Low 0.15 |
| Complaint | Confirmed fraud 0.75 | | Otherwise 0.35 |
| Business event | | | 0.20 |

A loss event's severity grows with the amount: `0.3 + log10(loss) / 6`, at most 1.

## Repeats, corrections and retractions

- An identical record is ignored.
- A higher version replaces the lower one; an older version arriving later is kept as history only.
- A record cancelled, marked a false alarm, or closed as customer error, family member or no fault found carries no
  weight.
- Two near-identical complaints on one channel within an hour count once.

## Readings (telemetry)

Read in bulk. Seconds become milliseconds and fractions become percentages; a unit the sender states is trusted. A
blank value stays blank and counts as a gap; nothing is filled in. Of two readings for the same system and hour the last
wins. Extreme values are kept, because the comparison method copes with them.

## Messy files

Files saved by Excel (byte-order mark, Windows line endings), extra columns and any ISO-8601 spelling of a time are read.
Text must be UTF-8; other encodings are rejected with a message.
