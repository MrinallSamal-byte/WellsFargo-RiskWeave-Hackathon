# 9. Screens

[Index](README.md) · [Next: running it](10-running.md)

Code: `code/web/src/`. The app is served at `http://localhost:8080/`.

## Always on screen

- **Timeline bar:** "Day N / 90" counts the days fully replayed, and "records to" gives the last date whose records are
  all in. Play, +1 day, +7 days, End, and (admin) Reset. Time only moves forward; to go back, reset.
- **Sidebar:** full on wide screens, an icon rail on tablets and smaller laptops (hover an icon for its name), and a
  slide-in menu on phones. The panel button at the left of the top bar collapses or expands it (on tablets it opens
  the full menu); on laptops and wider your choice is remembered.
- **Notices:** when the replay raises a risk (Emerging, Needs investigation or a new pattern), a notice says so with a
  Review button, whichever screen you are on.
- **Dates** read "18 Oct 2026" everywhere (charts use "18 Oct").
- **Keyboard:** every clickable row can be reached with Tab and opened with Enter.
- **Search** (Ctrl or Cmd + K, or `/`): jump to a screen, a risk or an action.
- **Acting as:** Viewer, Analyst, Reviewer or Admin. Viewers see no replay controls.
- **Ask a question:** the assistant.
- Shortcuts: `.` advances a day, `>` seven days.

## Pages

| Screen | Use it to |
|---|---|
| **Dashboard** (`/`, the landing page) | The overall picture in charts: one sentence on what to do first, confidence over time for each raised risk against the watch and emergence lines, where every tracked risk stands, records arriving per day by source, who has reviewed what, feed health, control test results and the systems mentioned most. Every chart has one sentence saying what it shows today |
| **Risk Radar** (`/radar`) | Status, search and sort are kept in the address (e.g. `/radar?status=EMERGING`). See raised risks ranked, with status, score, confidence, records per day, 7-day outlook, owner and what is overdue; and a likelihood-against-impact map |
| **Risk review** (open a risk) | Read the case and decide. Tabs below |
| **Signals** | Browse records in plain words (kind, severity as a percentage, data notes), see which raised risk each record supports, hide or show set-aside records (withdrawn or near-duplicate), filter by system name; filters stay in the address. Also: telemetry against its normal range, quarantined records, add a test record (a working sample for each source) |
| **Data Health** | See which feeds are late or quiet |
| **Knowledge Graph** | Explore connections around any entity, step back in time, see blast radius for a system, export |
| **Controls** | Last test, evidence pressure, overdue or mismatched controls, coverage gaps |
| **Playbooks** | Owners, actions and escalation by risk theme |
| **Human oversight** | Thresholds, how close each risk is to the line, a "what if" slider (preview only), response times, who may do what |
| **Audit Trail** | The log, with chain verification and export. "This replay" (default) shows entries since the last reset; "Everything kept" shows every replay the log has recorded. The chain check always covers everything |
| **Evaluation** | Shows the committed results (`code/web/src/data/evaluation_snapshot.json`, refreshed by `code/scripts/run_evaluation.py`) until an admin runs a fresh one; compares with simple threshold alerts |
| **How it works** | Method and configuration in the app |

## The risk review page

Top: "Risk N of M" with previous and next (same order as the register, so a reviewer can work through the queue);
state, review status, score, confidence with range, number of records, safety checks, owner, key dates and the
reference IDs to quote elsewhere; then the summary, what is being tested, a picture of the records over time, and the
forecast. On wide screens the review panel stays in view while you scroll.

**First visit:** the Dashboard shows a three-step guide until you close it; the Guide button brings it back.

| Tab | Shows |
|---|---|
| Why now? | What changed, harmless explanations weighed, other possible explanations |
| Action plan | What to do, from the playbook and this risk's own gaps |
| Timeline | Confidence over time and state changes |
| Evidence | Every record, its weight, the effect of removing it, and "Challenge" |
| Why it fired | Each factor's push up or down, and the safety checks |
| Graph | The connections behind the risk |
| Impact & controls | Blast radius and control tests to run |
| Uncertainty | Contradictions, gaps, late data, open questions |
| Activity | Review decisions taken |

The **Your review** panel on the right holds the buttons. A closed risk offers only Reopen.

Earlier versions of a risk can be chosen at the top right; they are read-only.
