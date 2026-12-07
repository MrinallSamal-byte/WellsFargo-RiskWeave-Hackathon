# 12. Limits and words

[Index](README.md)

## What it cannot do yet

**Evidence**
- All data is synthetic; behaviour on real data is unknown.
- Weights and thresholds are judgement, tuned on one dataset, not learned from outcomes.
- The day a risk is raised is sensitive to noise.
- New-pattern discovery raises patterns that are not real ones.
- Card-not-present fraud, a defective release and a DDoS attack are never planted as real risks, so detecting them is untested.
- Text matching compares words and letters; it does not understand meaning.

**Running it for real**
- No sign-in, encryption in transit or rate limiting.
- A restart loses review decisions and hand-added records.
- One process and one SQLite file; large volumes and several instances are not tested.
- Response times are shown but not enforced; no notifications are sent.
- Masking misses names, national ID numbers and non-US phone formats.
- Promoting a pattern to the risk list changes nothing.

## What would make it usable on real data, in order

1. Replay real past incidents and tune and test the weights on them.
2. Real authentication and server-side permissions.
3. Keep decisions across restarts; move to a database that serves several instances.
4. Load tests at real volumes.
5. Connectors to the source systems with monitoring of the feeds.

## Words

| Word | Meaning |
|---|---|
| Signal | One record or derived event |
| Tick | One simulated day |
| Telemetry | Hourly system readings |
| KRI | Key risk indicator: a number watched against amber and red limits |
| ORE | Operational risk event: a recorded loss |
| Failure mode | A known kind of risk, such as account takeover |
| Hypothesis | A failure mode on a group of connected systems, being scored |
| Insight | The full, versioned case for a raised hypothesis |
| Anomaly episode | A stretch of unusual readings |
| Burst | An unusually high daily count |
| Counter-evidence | Evidence that argues against the risk |
| Safety check (gate) | A minimum that must be met before "Emerging" |
| Hysteresis | Rules that stop a status flickering |
| Blast radius | What depends on a system |
| Quarantine | Where unusable records are kept, with the reason |
| Determinism hash | A fingerprint showing two runs gave identical results |
