# 6. Scoring and decisions

[Index](README.md) · [Next: explanations and advice](07-explanations-and-advice.md)

Code: `code/src/riskweave/detection/`. Values: [rules.yaml](reference-config.md). A worked example with real numbers is
in [UNDERSTAND.md](../UNDERSTAND.md).

The system is **not a trained model**. It is a visible sum whose weights were chosen by judgement and tuned on data
version A.

## What is scored: a hypothesis

"Is *this kind* of risk developing on *these connected systems*?" Each day, for each failure mode, the supporting
records of the last 21 days are grouped by systems that are connected (depends on, supports, operates on, monitors,
owns). A group keeps its identity from day to day while at least 30% of its systems overlap.

## How much one record counts

`weight = severity × link strength × source reliability × age × adjustments`

| Source | Reliability | | Adjustment | Effect |
|---|---:|---|---|---|
| Loss event | 0.95 | | Age | halves every 7 days (losses 14, control tests 21) |
| Control test, incident | 0.90 | | Open issue, ongoing episode | does not age |
| Indicator, issue | 0.85 | | Explained by a known event | × 0.2 |
| Anomaly episode | 0.75 | | Challenged by a reviewer | × 0.5 |
| Defect, burst | 0.70 | | Isolated spike | × 0.3 |
| Security alert | 0.60 | | Retracted or false alarm | 0 |
| Complaint | 0.55 | | | |
| Change | 0.40 | | | |
| Business event | 0.30 | | | |

## The nine factors (each 0 to 1)

| Factor | Measured as | Weight |
|---|---|---:|
| Accumulation | `1 − e^(−total weight / 2)` | +2.8 |
| Diversity | Kinds of record with total weight ≥ 0.1: one scores 0, four or more score 1. Changes and business events do not count | +1.2 |
| Independence | Different source systems: four or more score 1 | +0.4 |
| Persistence | Active days in the last 14 (7 or more score 1), a little more for recurrences | +0.9 |
| Trend | 60% "more frequent than before", 40% "severity rising", only when unlikely to be chance | +1.6 |
| Control weakness | Failed test 0.9, red control indicator 0.7, partly effective 0.6, open issue on a control 0.5, amber 0.4, not tested 0.3 | +1.1 |
| Spread | Systems, processes, vendors involved: five or more score 1 | +0.4 |
| Impact | Largest of money lost (`log10 / 6`), customers affected (`/ 5000`) and a complaint burst | +1.4 |
| Counter-evidence | `1 − e^(−counter weight / 1.5)`, from passed control tests, green indicators, vendor all-clear notices, closed-without-impact and retracted records, and explained weight | **−2.0** |

A summary of records already in evidence adds weight but is not counted as an extra kind of source or system.

## The score

`p = sigmoid(−4.3 + Σ weight × factor)`. The starting point of −4.3 says risks are rare (about 1%). A total of 0 is
50%, +1.4 about 81%. Every factor's contribution is stored and shown.

## Low and high estimates

| Estimate | Computed with |
|---|---|
| Likely | the sum above |
| Low | records naming unknown systems left out |
| High | unknown systems counted fully, late records treated as fresh, contradicting counter-evidence ignored, every gap in readings assumed to hide bad news |

An 80% interval (Beta distribution) is also kept; it is wider when there are few records or missing data.

## Six safety checks

| Check | Requires |
|---|---|
| G1 | At least 3 records with weight ≥ 0.1 |
| G2 | At least 3 kinds of source |
| G3 | Records spread over at least 3 days |
| G4 | No single record carries more than 60% of the weight |
| G5 | Counter-evidence below 0.60 |
| G6 | At least one real record beyond derived episodes |

## States

| State | Entered when |
|---|---|
| **Watch** | likely ≥ 0.30 with at least 2 records |
| **Emerging** | **low** ≥ 0.74, all six checks pass, and it is still moving (trend above 0, or strong accumulation or impact) |
| **Needs investigation** | (a) high ≥ 0.74 but low below it, with 2+ source kinds and no dominant record; or (b) likely ≥ 0.50 with a contradiction and a wide low–high gap; or (c) likely ≥ 0.74 but the evidence is thin on source kinds or span |
| **Resolving** | after Emerging or Needs investigation, likely below 0.50 for 3 days running |
| **Closed** | resolving, then below 0.30 for 7 days |
| (none) | Watch fades after 5 days below 0.30 |

Raising on the **low** estimate means unknowns can never push a risk over the line. The other rules (*hysteresis*) stop
a status flickering from day to day.

**After a dismissal** the hypothesis is muted until its score rises by 0.15 **and** at least 2 new records arrive.

## New patterns (nothing in the list fits)

1. Take records whose best link to any known risk is below 0.40, from the last 14 days.
2. Connect those that share systems and wording and are close in time (at most 5 days).
3. Group them (Louvain community detection, fixed seed).
4. Keep a group with 4+ records, 3+ kinds, 3+ days, enough total weight, a rising trend and score ≥ 0.60 (starting point −3.5).
5. Show it as **Novel pattern** once it has stayed for 3 days.

This is the weakest part: it also groups unrelated records. Its safety checks are shown but do not decide, and it has no
separate low and high estimates. A person names it.

## A label that never affects the score

`scenario_match.py` notes which known signature a group resembles, for explanation only.
