# Understanding RiskWeave

A plain-language guide to how everything works: where the data comes from, how it is cleaned, what a prediction is
based on, how much each thing weighs, and how well it holds up.

**Contents:** [Problem](#1-the-problem) · [Daily steps](#2-what-happens-each-day) ·
[Making the data](#3-how-the-data-is-made) · [Cleaning](#4-how-the-data-is-cleaned) ·
[Change over time](#5-spotting-change-over-time) · [Linking](#6-how-records-are-connected) ·
[Record weight](#7-how-much-one-record-counts) · [Prediction](#8-what-a-prediction-is-based-on) ·
[Example](#9-a-real-example) · [Doubt](#10-low-and-high-estimates) · [Statuses](#11-when-something-is-raised) ·
[New patterns](#12-finding-things-nobody-listed) · [Score and forecast](#13-score-and-7-day-forecast) ·
[AI](#14-where-the-ai-is) · [People](#15-people-stay-in-control) · [Screens](#16-the-screens) ·
[Results](#17-how-we-know-it-works) · [New data](#18-does-it-work-on-data-it-was-not-built-on) ·
[Limits](#19-what-it-cannot-do-yet) · [Running](#20-running-it) · [Words](#21-words-used)

## 1. The problem

Big risks rarely arrive as one loud event. They build up as small things: a few failed logins here, a late control test
there, two customer complaints, a software defect. Each one looks harmless. Together they can mean that something is
about to go wrong.

It is the same way a doctor works. One headache means little. A headache, plus poor sleep, plus rising blood pressure,
over two weeks, is worth acting on.

RiskWeave watches for that build-up and tells a person about it early, with the evidence. It does **not** make
decisions. It recommends. A person decides.

## 2. What happens each day

The system moves through time one day at a time.

| Step | What happens | Why |
|---|---|---|
| 1. Take in records | Reads the records reported by that day, cleans them and sets bad ones aside | Signals sit in many separate systems |
| 2. Watch the numbers | Compares system readings and record counts with what is normal | A number is only unusual compared with its own history |
| 3. Connect the dots | Links each record to applications, controls, vendors and risk types | Two records that never mention each other can point at the same system |
| 4. Score | Works out how strong the case is for each possible risk | One comparable number, built from parts you can inspect |
| 5. Check | Applies safety checks before raising anything | Stops one noisy event from setting off an alarm |
| 6. Explain | Writes up the evidence, what argues against it, and what is unknown | People cannot challenge a number alone |

It only ever uses records that had been reported by that day. It cannot see the future, even though the test data
contains it. Without this rule the results would be meaningless.

## 3. How the data is made

All data is invented. It describes a fictional bank, **Meridian Digital Bank**. No real customer, account, card or
company data is used. A [diagram](../artifacts/arch/data-generation.png) shows the whole path.

One script (`code/src/datagen/`) writes it in this order:

1. **Build the bank.** 11 applications, 6 business processes, 4 vendors, 7 teams, 9 controls, 7 key risk indicators,
   5 risk themes, 6 known ways of failing, and who depends on whom.
2. **Write normal life.** Hourly readings that rise and fall with the time of day and are quieter at weekends, plus
   everyday incidents, defects, changes, security alerts and complaints drawn at random around a typical daily number.
3. **Plant five stories**, each with its own timeline (table below).
4. **Add seven false leads** that must stay quiet, such as a family member's transfer, a blocked bot flood, a one-hour
   spike and a security feed that goes silent for ten hours.
5. **Add imperfections:** reports that arrive late, hours of missing readings, a vendor notice that contradicts the
   evidence, and some records filed under the wrong category.
6. **Write two separate things:** the records the app may read, and an answer sheet the app never reads.

| Story | What is planted | Right answer |
|---|---|---|
| 1. Account takeover | A release leaves the device ID empty, a fraud rule silently passes it, logins are attacked, losses follow | Raise it before the loss |
| 2. Capacity | A database pool is cut, timeouts climb, a short recovery, then an outage | Raise it before the outage |
| 3. Campaign | A cashback campaign brings more traffic and complaints while systems stay healthy | Stay quiet |
| 4. Vendor | A late incident, missing readings and a notice saying all is well | Ask for investigation |
| 5. Duplicate debits | A broken retry safeguard posts payments twice; no known risk type covers it | Flag a new pattern |

The timeline is 90 days: days 1 to 34 are normal running, the risks build from day 35, and the end is a quiet tail.
Version A has about 113,900 rows, almost all of them hourly readings. The same random seed always writes the same files.

Five versions are made: **A** (used to build and tune), **B** (new random noise), **C** (the two real risks start two
weeks later; the duplicate debits one week later), **D** (no real risk) and **E** (security alerts removed, noisier).

## 4. How the data is cleaned

Every record goes through these steps. Settings live in `code/config/source_mappings.yaml` and `severity_maps.yaml`.

**1. One common shape.** Each source names its columns differently. They are mapped to the same fields: what, when it
happened, when it was reported, how severe, and which systems it names.

**2. Severity on one scale.** Each source's own labels become a number from 0 to 1.

| Source | 1.0 or highest | Middle | Lowest |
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

**3. Hide personal data.** Email addresses, US-style phone numbers, bank account numbers (IBAN), card numbers and real
network addresses are masked. Names and street addresses are not detected.

**4. Reject what cannot be trusted** (kept in *quarantine* with the reason, never scored): no ID, a time that cannot be
read, an event dated in the future or after it was reported (by more than a day), a number that is not a number, or a
record over 64 KB.

**5. Mark what is doubtful** (kept, but labelled): reported more than 48 hours late, names a system we do not know,
time without a time zone, small clock differences (under 10 minutes are corrected), negative loss set to zero, empty
text.

**6. Handle repeats and corrections.** An identical repeat is ignored. A newer version replaces the older one. A record
that was cancelled, was a false alarm, or was closed as customer error, family member or no fault found carries no
weight. Two near-identical complaints within an hour on one channel count once.

**7. Readings (telemetry).** Seconds are converted to milliseconds and fractions to percentages. A blank value stays
blank and is treated as a gap; it is **not** filled in with a guess. Of two readings for the same system and hour, the
last wins. Extreme values are not deleted: the comparison method below is built to cope with them. A unit the sender
states is trusted; the app only guesses seconds when no unit is given.

**8. Cope with messy files.** Files saved by Excel (with a hidden marker at the start), extra columns and any standard
way of writing a time are read. One broken record is set aside and the rest carry on, even if it arrives twice. If the
sender corrects a set-aside record and sends it again, it is accepted. Records you add by hand or upload are linked at
once and scored at the next day.

## 5. Spotting change over time

| What | How | Why this way |
|---|---|---|
| What is normal | The middle value (median) of the past 14 days for the same hour and kind of day, and how widely values usually vary | One wild value barely moves a median |
| How unusual | Distance from normal, in units of the usual variation | Makes different metrics comparable |
| Unusual spell (*episode*) | Small daily excesses that add up, or 3 unusual days out of 5, or 4 unusual hours in a day | Slow drift matters as much as a jump |
| One-off spike | A single extreme hour is marked and counts for less than a third | One blip is usually noise |
| Burst | A daily count of alerts or complaints far above its usual rate, at least 3 | Counts of rare things need their own test |
| Gap | Readings missing for 6 hours or more | Silence is not good news |
| Getting worse | Is it more frequent this week than in the two before? Is severity trending up? | Direction matters, not only level |
| Feed health | A source that stops, runs very late or sends rubbish is flagged | Missing data widens the doubt |

## 6. How records are connected

A **knowledge graph** is a map of things (applications, controls, vendors, processes, teams, risk types, records) and
the connections between them ("affects", "depends on", "protects against", "points to").

A record is linked to a risk type in three ways:

1. **It names it** (an ID in the record).
2. **Its wording is similar.** Both texts are turned into word and letter-group counts, with common banking synonyms
   treated as the same, and compared. 60% of the likeness comes from words and 40% from letter groups. The matcher learns
   its vocabulary from the risk descriptions and a fixed word list, never from the test records.
3. **It is close in the map.** The application it mentions depends on, or protects, something tied to that risk. The
   further away, the weaker.

The three are combined so that two weak reasons are stronger than one, but never certain. A link below 0.30 does not
count as evidence. Other connections note what happened before what, which change may have caused harm, which campaign
explains a spike, what contradicts what, and which fix repairs which defect.

## 7. How much one record counts

> weight = severity × link strength × source reliability × age × adjustments

| Source | Reliability |
|---|---|
| Recorded loss | 0.95 |
| Control test, incident | 0.90 |
| Risk indicator, issue | 0.85 |
| Unusual-reading episode | 0.75 |
| Defect, burst | 0.70 |
| Security alert | 0.60 |
| Complaint | 0.55 |
| Change | 0.40 |
| Business event | 0.30 |

| Adjustment | Effect |
|---|---|
| Age | Halves every 7 days (14 for losses, 21 for control tests). Open issues and ongoing episodes do not fade |
| Explained by a known event | Cut to one fifth |
| Challenged by a reviewer | Halved |
| One isolated spike | Multiplied by 0.3 |
| Cancelled or false alarm | Zero |

These numbers were **chosen by judgement**, not learned from real outcomes.

## 8. What a prediction is based on

A prediction is the chance-like number for one question: "is *this kind* of risk developing on *these connected
systems*?" It looks at linked records from the last 21 days. It is not a trained machine-learning model. It is a fixed,
visible sum.

Nine factors are each worked out as a number from 0 to 1:

| Factor | How it is measured | Weight |
|---|---|---:|
| Accumulation | Total record weight; more adds less and less | +2.8 |
| Diversity | Kinds of record: 1 kind scores 0, 4 or more score 1 (changes and business events do not count) | +1.2 |
| Independence | Different source systems: 4 or more score 1 | +0.4 |
| Persistence | Active days in the last 14: 7 or more score 1, repeats add a little | +0.9 |
| Trend | 60% "more frequent than before" and 40% "severity rising", only when unlikely to be chance | +1.6 |
| Control weakness | Failed test 0.9, partly effective 0.6, open issue on a control 0.5, red control indicator 0.7 | +1.1 |
| Spread | Systems, processes and vendors involved: 5 or more score 1 | +0.4 |
| Impact | Money lost, customers affected, or a burst of complaints, whichever is highest | +1.4 |
| Counter-evidence | Passed control tests, all-clear notices, green indicators, explained records | **−2.0** |

**The sum.** Start at **−4.3** (risks are rare, so the starting point is "about 1%"). Add each factor times its weight.
Turn the total into a number between 0 and 1 with the standard S-shaped curve: a total of 0 gives 50%, +1.4 gives about
81%, −2 gives about 12%.

**Why this and not a black box?** Every part can be shown and argued with, and the same data always gives the same
answer. Training a model would need years of real outcomes, which we do not have.

## 9. A real example

Account takeover on 18 October, the day it was raised (version A, 8 records):

| Part | Value | × weight | Adds |
|---|---:|---:|---:|
| Starting point | | | −4.300 |
| Accumulation | 0.612 | 2.8 | +1.714 |
| Diversity | 1.000 | 1.2 | +1.200 |
| Independence | 1.000 | 0.4 | +0.400 |
| Persistence | 1.000 | 0.9 | +0.900 |
| Trend | 0.513 | 1.6 | +0.821 |
| Control weakness | 0.600 | 1.1 | +0.660 |
| Spread | 1.000 | 0.4 | +0.400 |
| Impact (no loss yet) | 0.000 | 1.4 | 0.000 |
| Counter-evidence | 0.181 | −2.0 | −0.363 |
| **Total** | | | **+1.432 → 81%** |

All six safety checks passed. The strongest record was a fall in one-time-code delivery: severity 0.954 × link 0.621 ×
reliability 0.75 × age 1.0 = weight 0.44.

## 10. Low and high estimates

One number would hide how sure we are, so there are three.

- **Likely:** the sum above.
- **Low:** the same sum **without** records that name something unknown.
- **High:** unknown names counted fully, late records treated as fresh, contradictions ignored, and every gap in the
  readings assumed to have hidden bad news.

A wide gap between low and high means "we do not really know yet". An 80% range is also shown, which is wider when
there are few records.

## 11. When something is raised

| Status | When | What you should do |
|---|---|---|
| Watch | Likely estimate at least 30%, with 2 or more records | Nothing yet |
| Needs investigation | Could be serious, but evidence is missing or conflicting | Someone checks |
| Emerging | The **low** estimate is at least 74%, all six checks pass, and it still has momentum (growing, heavy, or causing harm) | Review now |
| Novel pattern | Related records that match no known risk type | Take a look |
| Resolving | Raised earlier and now fading | Confirm it is over |

Emerging uses the low estimate on purpose: the case must stand even if the doubtful evidence is thrown out.

**The six safety checks:** at least 3 meaningful records; at least 3 kinds of record; spread over 3 days or more; no
single record over 60% of the case; counter-evidence not too strong; and at least one record that is not an automatic
reading or count.

**No flickering.** A raised risk must stay below 50% for 3 days before it moves to Resolving. A dismissed risk stays
quiet unless it rises by 15 points **and** at least 2 new records arrive.

## 12. Finding things nobody listed

Records that fit no known risk type well are compared with each other. Those that share systems and wording and happen
close together are grouped. A group is shown as a **novel pattern** when it has at least 4 records of 3 kinds over 3
days, is strong enough, and has stayed stable for 3 days. A person has to name it.

This is the **weakest part**: it also groups unrelated records. The six safety checks are shown for novel patterns, but
they do not decide whether a pattern is raised.

## 13. Score and 7-day forecast

These are **advice only**. They never raise, change or close anything.

**Score out of 100** = likelihood × impact, reduced by up to 40% when controls are working. Impact is observed harm
(35%), severity of the records (35%) and business processes affected (30%). Critical is 60 and above, High 40, Medium 20.

**Forecast:** the trend of the last 7 daily scores, softened, with a range. If a risk has not been re-scored recently it
makes no forecast. On version A, over 31 past forecasts the average miss was about 10 points; assuming "nothing will
change" missed by about 17. A small test on made-up data: a sign, not proof.

## 14. Where the "AI" is

| Used for | Method | Can it raise an alert? |
|---|---|---|
| Matching wording to risk types | Text similarity | Yes, as one input |
| Spotting unusual readings and bursts | Statistics | Yes, as one input |
| Reasoning over connections | Knowledge graph | Yes, as one input |
| Finding new patterns | Clustering | Yes, as a novel pattern |
| Forecast and risk score | Trend model and formula | **No** |
| Rewording the summary | Language model, **off by default** | **No** |

A language model never decides anything. If switched on, every number and record it mentions must really exist, or a
fixed template is used instead.

## 15. People stay in control

| Role | Can do |
|---|---|
| Viewer | Read only (a screen setting) |
| Analyst | Acknowledge, investigate, ask for information, challenge evidence, add notes, escalate, dismiss with a reason |
| Reviewer | All of that, plus approve someone else's escalation, confirm and reopen |
| Admin | All of that, plus reset the replay and run the evaluation |

There is no real sign-in: roles are for the demonstration. Every change is written to an audit log where each entry is
sealed to the one before, so editing an entry is detected.

## 16. The screens

| Screen | Use it to |
|---|---|
| Risk Radar | See what needs a decision, how serious, and who owns it |
| A risk (click a row) | See the evidence over time, score and forecast, and record your decision |
| Signals | See what has come in, and what was rejected |
| Data Health | See which feeds are late or silent |
| Knowledge Graph | See what the evidence is connected to |
| Controls | See which controls are failing, untested or under pressure |
| Playbooks | See who owns each kind of risk and what to do |
| Human oversight | See the thresholds, response times and roles |
| Audit Trail | See every action and check nothing was altered |
| Evaluation | See how the system did on the test cases |
| How it works | A short on-screen version of this guide |

## 17. How we know it works

A separate program compares what was raised with the answer sheet.

- **Real risks** pass when raised for the first time inside the expected days.
- **The vendor story** passes when it asks for investigation and never claims certainty.
- **The campaign** passes when it stays quiet.
- **The new pattern** passes when a novel pattern first appears on the affected systems inside the expected days. What
  the records say is not checked.
- **False alerts** count Emerging and Needs investigation only. Novel patterns are counted separately.

Settings were tuned on version A only, then left unchanged.

| Version | What changed | Passed | False alerts | Novel patterns raised (not the planted one) |
|---|---|---|---:|---:|
| A. main | The one used for building | 5 of 5 | 0 | 3 (2) |
| B. new random noise | Same story | 5 of 5 | 0 | 5 (4) |
| C. risks start later | Two weeks later | 4 of 5: capacity raised 2 days early | 0 | 6 (5) |
| D. no real risk | Only noise and decoys | Correctly raised no alert | 0 | 1 (1) |
| E. harder | No security alerts, more noise | 5 of 5 | 0 | 4 (2) |

Three random seeds (42, 7, 123) each pass 5 of 5. On version A the warning comes 7 days before the account-takeover
loss and 4 days before the outage. The duplicate-debit pattern is only recognised on the last day of its window.

**Compared with simple rules** on the same data (each is one threshold, untuned):

| Rule | Passed | What went wrong |
|---|---|---|
| RiskWeave | 5 of 5 | |
| Any red risk indicator | 1 of 5 | Red only after the loss and the outage |
| Any reading far from normal | 0 of 5 | Fires constantly (305 system-days), including on the campaign |
| 3 incidents or issues in a week | 2 of 5 | Usually too early; it does catch the capacity risk |

## 18. Does it work on data it was not built on?

**Not everywhere.** After tuning was finished, the unchanged rules were run on 33 datasets they had never seen
([full table](../artifacts/test-results/generalization.md), `code/scripts/run_generalization.py`). None crashed.

| What was changed | Datasets | Scenarios passed | False alerts |
|---|---:|---:|---:|
| New random seed | 10 | 44 of 50 | 0 |
| Risks start later | 3 | 13 of 15 | 0 |
| Half to double the noise | 3 | 15 of 15 | 0 |
| One source removed | 11 | 51 of 55 | 0 |
| Every system and control ID renamed | 1 | 5 of 5 | 0 |
| No real risk | 5 | 5 of 5 | 0 |

**The weak spot.** On 6 of the 10 new seeds, the account takeover is raised on 13 or 14 October. The expected window
starts on the 17th, and a marketing campaign starts on the 14th. These used to count as both *too early* and a
*false alert*. On inspection, the alert is built from the account-takeover records themselves (5 of 6 on seed 1, none
from the campaign), so the evaluation now scores it once, as too early (ADR-014). The cause is a narrow margin: the low estimate reaches 0.75 to 0.79 against a bar of 0.74, so a
little random noise decides the day. The bar was **not** moved to make these pass: tuning on test data would hide the
weakness, and the challenge says to tune on version A only.

**Other misses.** The vendor story is missed when telemetry, incidents, risk indicators or issues are removed (there is
then too little evidence). The capacity risk is raised 2 days early when it starts later.

**Messy delivery.** The same data was also damaged the way real feeds are
([table](../artifacts/test-results/stress.md), `code/scripts/run_stress.py`). Shuffled rows, repeated records,
Excel-saved files, extra columns and different time formats give exactly the same results. With broken rows, 10% of
records lost, 10% arriving late, the whole story moved a year later, or three times the background noise, all five
scenarios still pass.

**What this does and does not show.** Renaming every ID changes nothing, so the rules do not rely on particular names.
All 33 datasets come from the same generator, so none of this shows how the system behaves on real bank data.

## 19. What it cannot do yet

- All data is made up. Nothing here proves how it would behave on real bank data.
- Weights and thresholds were chosen by judgement, not learned from real outcomes.
- Novel pattern detection is the weakest part: it raises extra patterns, including on data with no real risk.
- Text matching works on shared words and letters. It does not understand meaning the way a person does.
- For a novel pattern, the percentage shows how tightly the records group, not how likely harm is.
- Personal names and street addresses are not masked.
- Restarting the app replays from day 1 and clears review decisions and records added by hand. Only the audit log
  stays.
- There is no sign-in. The app believes the role the browser sends.
- Card-not-present fraud, defective release and DDoS have never been tested on a real case; the tests only show that
  look-alike activity stays quiet.
- There are no transaction totals by channel or region, which the challenge guide suggests.
- Readings carry one time stamp, so late readings are not simulated.
- Some parts of the test data are smaller than the guide's approximate sizes:

| Item | In the test data | Suggested |
|---|---:|---:|
| Business events | 2 | 5–10 |
| Controls | 9 | 10–20 |
| Control tests | 14 | 15–30 |
| Security alerts | 1,263 | 2,000–3,000 |
| Risk types (failure modes) | 6 | 8–12 |

## 20. Running it

```bash
docker build -t riskweave .
```

```bash
docker run --env-file .env.example -p 8080:8080 riskweave
```

Then open `http://localhost:8080`. It starts part-way through the story. Use **1d**, **7d** or **End** at the top to
move forward and watch risks appear.

## 21. Words used

| Word | Meaning |
|---|---|
| Signal / record | One item of information: an incident, a complaint, a reading |
| KRI | Key Risk Indicator, a number watched for warning signs |
| ORE | Operational Risk Event, a recorded loss or near miss |
| Control | Something meant to prevent or detect a problem |
| Failure mode / risk type | A known way things go wrong |
| Episode | A spell of unusual readings treated as one record |
| Hypothesis | "This risk may be developing here", scored each day |
| Insight | A hypothesis strong enough to show to a person |
| Counter-evidence | Information that suggests an innocent explanation |
