# 4. Change over time

[Index](README.md) · [Next: knowledge graph](05-knowledge-graph.md)

Code: `code/src/riskweave/temporal/`. Values: the `temporal` section of [rules.yaml](reference-config.md).

Records and readings are turned into a few kinds of change, and the important ones become records of their own
(**anomaly episodes** and **volume bursts**) that count as evidence.

## What is normal

For each metric and application: the **median** of the previous 14 days (excluding the last 24 hours), taken for the
same hour and kind of day (weekday or weekend), and the usual spread around it (median absolute deviation). A median
barely moves for one wild value. At least 48 points are needed. How unusual a value is, is its distance from the median
in units of the usual spread (a *robust z-score*).

## Anomaly episodes (readings)

Daily averages of the score feed a small state machine. For metrics where lower is worse, the sign is flipped.

| An episode starts when any of these holds | |
|---|---|
| Small daily excesses add up past a limit (CUSUM, k 0.5, h 4) | slow drift |
| 3 of the last 5 days are above 2 | persistent |
| A day averages above 2 with at least 4 such hours | sustained jump |

It **closes** after 2 normal days. If it starts again within 5 days it is the same episode **recurring**, which raises
persistence. A single hour beyond 6 with none of the above is an **isolated spike**: recorded, and counted at 0.3 of
its weight.

## Bursts (counts)

For security alerts and complaints, grouped by application and category: today's count against the average of the
previous 14 days (never below 0.5 a day), using a Poisson test. A burst needs a count of at least 3, a chance below 1%
and 7 days of history. Records naming no application are grouped together and link to nothing.

A burst summarises records that are already evidence, so it does not count as one more kind of source.

## Gaps

6 or more consecutive missing hours in a series. Gaps never count as "all clear": they widen the doubt
([page 6](06-scoring-and-decisions.md#low-and-high-estimates)).

## Getting worse

| Test | Question | Used when |
|---|---|---|
| Rate ratio (exact binomial) | Is it more frequent in the last 7 days than in the 14 before? | chance below 0.10 and at least 3 recent |
| Mann–Kendall | Is severity trending up? | chance below 0.20 and at least 4 records |

## Feed health

For each source: **silent** (quiet for more than 3 times its usual gap, with 3 or more records), **degraded** (slowest
5% arrive over 48 hours late, unusual daily volume, or anything quarantined) or **healthy**. Episodes and bursts are
made by the system, so they are not listed as feeds. Shown on the Data Health screen.

The usual gap is the larger of the median gap between arrivals and the average gap over the whole period seen (at
least 24 hours, or 12 for KRIs and security alerts). Sparse feeds such as issues arrive in clusters, so the median
alone called them silent between clusters. Daily volume is unusual when today is more than 3 spreads from the last
13 days, where the spread is at least the square root of (average + 1), as for counts; without that, one record on a
feed averaging 0.1 a day looked unusual. Feed health is shown to people only: detection never reads it.

## Built but not used

An EWMA chart and a lead–lag correlation function exist; the pipeline does not call them.
