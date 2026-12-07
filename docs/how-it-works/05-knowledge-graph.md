# 5. Knowledge graph

[Index](README.md) · [Next: scoring and decisions](06-scoring-and-decisions.md)

Code: `code/src/riskweave/graph/`, `semantic/`. Values: the `links` and `explained_by` sections of
[rules.yaml](reference-config.md).

The graph is a map of **things** (applications, processes, vendors, controls, indicators, teams, risk themes, failure
modes, records) and **connections** between them. It is how two records that never mention each other can be seen to
concern the same developing risk. It is kept in memory (NetworkX) and in SQLite with the date each connection became
known, so it can be viewed as it was on any day.

## How a record is linked to a risk type

| Way | How strong | Example |
|---|---|---|
| **It names it** | 0.9 to 1.0 | The record carries the control or indicator ID |
| **Its wording is similar** | 0 to 0.85 | "device binding skipped" against the account-takeover description |
| **It is close in the map** | falls with distance | The application it mentions depends on a system tied to the risk |

**Wording.** Both texts become counts of words (60%) and letter groups (40%), weighted by rarity (TF-IDF), after common
banking synonyms are made the same. The raw similarity `s` becomes `min(1, (s − 0.18) / 0.32) × 0.85`, and nothing below
0.18 counts. A record naming no system is scaled by 0.7. The vocabulary is learned from the risk descriptions, control
names and a fixed word list, never from the records being judged.

**Distance.** Link to the entity × strength of the path from entity to risk × 0.75, then × 1.0 for a control or
indicator, 0.85 for a vendor, 0.5 for an application or process.

**Combined.** `1 − (1 − named) × (1 − wording) × (1 − 0.8 × distance)`: two weak reasons beat one, but never reach
certainty. Halved if the record names an unknown system, zero if retracted. A record supports a risk only at **0.30**
or more.

## The eight linkers, in order

| Linker | Connections it adds |
|---|---|
| Explicit | `AFFECTS`, `TESTS`, `OBSERVES`, `INTRODUCED_BY`, `REMEDIATES` from IDs written in the record |
| Entity inference | Systems and processes implied by the text or reference data |
| Semantic | `INDICATES` (likely risk type) and `RELATED_TO` between records within 14 days sharing a system |
| Graph path | `INDICATES` by distance, and the combined strength |
| Temporal | `PRECEDES`; a change within 72 hours before harm as possible `INTRODUCED_BY` |
| Explained by | `EXPLAINED_BY` a campaign, holiday or planned maintenance |
| Contradiction | `CONTRADICTS` |
| Remediation | A fix matching an earlier defect |

## Explained by something harmless

A campaign, holiday or market event explains a record when they overlap in time, share an application, and the record
looks like what the event would cause. Planned infrastructure maintenance explains disruption on the same system. An
explained record keeps **one fifth** of its weight. This is how the cashback campaign stays quiet.

## Contradictions

Evidence that argues the other way is kept and shown, never silently resolved:

- a control test that passed although harm was recorded (noted if the test period does not cover the event);
- a vendor notice saying "operational" against an incident involving that vendor;
- an indicator reading green while an incident or anomaly says otherwise.

## Using the graph

Queries give the supporting and opposing records for a risk, the strongest paths and the sub-graph behind an insight.
The **blast radius** walks who depends on an application, vendor or control, up to four steps. The graph can be exported
as JSON, GraphML or Cypher.
