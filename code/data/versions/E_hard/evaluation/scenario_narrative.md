# Scenario Narrative (Evaluation-Only)

This file documents the ground-truth scenarios generated for Meridian Digital Bank (D1 = 2026-09-01 to D90 = 2026-11-29).
The detection system is strictly isolated from this directory.

1. **SCN-1 (TRUE_EMERGENCE — FM-ATO, window D33..D39, materialises D41):**
   Release 7.4 introduces a mobile device-fingerprint SDK race leaving `deviceId` empty. The P2P velocity rule
   (`CTL-FRD-03`) silently treats missing device attributes as pass. After temporary hotfix recovery D30..D32,
   null rate climbs again on D33 while credential stuffing surges, SMS OTP degrades into email fallback (D34),
   KRIs turn Amber (D35/D37), and small fraud OREs escalate until a $186k weekend drain on D41.

2. **SCN-2 (TRUE_EMERGENCE — FM-CAP, window D58..D61, materialises D62):**
   Payment gateway DB connection pool is downsized (D51), causing climbing pool utilization and 504s. `CTL-CAP-01`
   is Ineffective because autoscaling only watches CPU. Pod restarts yield a temporary 36h recovery (D56..D57),
   followed by Sev3 timeouts, Amber KRI-03, and a Sev2 outage on D62.

3. **SCN-3 (NO_EMERGENCE — Festive Cashback Campaign, D44..D50):**
   A planned promotional campaign (`expected_volume_uplift_pct=60`) drives +60% request volume and promotional
   cashback complaints while pool utilization remains healthy and `CTL-CAP-01` tests Effective. Anomalies are
   explained by the business event and decay cleanly after D50.

4. **SCN-4 (AMBIGUOUS — FM-TPV, window D36..D45):**
   KRI-04 reaches Amber (D28), an incident on D32 arrives late on D36 (`LATE_ARRIVAL`), 40h of `APP-CRD` telemetry
   are missing D33..D34 (`DATA_GAP`), vendor notice claims normal operations (D35, `CONTRADICTION`), and a
   `CTL-TPV-01` Effective test covers only D22..D31 (stale sample period). System must surface `NEEDS_INVESTIGATION`,
   never `EMERGING`.

5. **SCN-5 (NOVEL — Duplicate Debits, window D58..D66):**
   Broken idempotency in `APP-P2P` release 3.2 causes double postings in `APP-LDG` (`duplicate_postings`,
   `refund_count`, KRI-05 Amber, ORE refunds, customer double-charge complaints, `CTL-REC-01` issue). No failure
   mode in the taxonomy covers data integrity / duplicate postings (`RT-DATA`), so RiskWeave discovers a
   `NOVEL_CANDIDATE`.

6. **Noise & False Leads (NL-1..NL-7):**
   Isolated single-point anomalies, family-member P2P error, WAF-mitigated bot/card-testing bursts, coincidental
   changes, and a D47 06:00–16:00 SIEM feed silence with delayed 18:00 backlog arrival.
