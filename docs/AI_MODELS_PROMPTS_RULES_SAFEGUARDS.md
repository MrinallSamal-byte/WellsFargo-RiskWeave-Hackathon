# RiskWeave: AI Models, Prompts, Rules & Safeguards Register

This document records all deterministic models, machine-learning / NLP components, optional LLM integrations, rule parameters, and AI safety guardrails implemented in **RiskWeave**.

---

## 1. Non-AI Deterministic Core vs. Optional LLM Explanation Layer

| Layer | Component | Purpose | Can It Alter Scores / Gates / States? |
|---|---|---|---|
| **Deterministic** | `riskweave.ingest` | Schema validation, quarantine, PII masking (email addresses, US-format phone numbers, IBANs, Luhn-valid card numbers, and IPv4 addresses outside the RFC 5737 documentation ranges), dedupe, late-arrival tagging | No (data normalization only) |
| **Deterministic** | `riskweave.temporal` | Rolling 14d median+MAD baselines, CUSUM, Poisson bursts, Mann-Kendall severity trend, exact Poisson rate-ratio, gap detection (EWMA and lead-lag functions exist but the pipeline does not call them) | Upstream anomaly/burst signals only |
| **Deterministic** | `riskweave.semantic` | Fixed-corpus TF-IDF (`TfidfVectorizer` word 1–2 grams 60% + char_wb 3–5 grams 40%) + `lexicon.yaml` synonym expansion (`config_hash` covered) | Provides semantic similarity weight `c_sem` into KG linker & residual novel similarity |
| **Deterministic** | `riskweave.graph` | Bitemporal SQLite+NetworkX KG, 8 modular linkers (`explicit`, `entity_inference`, `semantic`, `graph`, `temporal`, `explained_by`, `contradiction`, `remediation`), noisy-OR fusion | Computes edge confidences; respects human `disputed` flags |
| **Deterministic** | `riskweave.detection` | 8 log-odds features (`f_acc..f_impact - f_counter`), Beta 80% CI, `p_pess`/`p_mid`/`p_opt` bounds, hard sufficiency gates G1–G6, hysteresis state machine, Louvain novel discovery | **Sole authority** on quantitative scores, states, and gates |
| **Deterministic** | `riskweave.explain` | Template narratives (`narrative_template.py`), Leave-One-Out sensitivity (`sensitivity.py`), timeline & EvidenceSubgraph export | Primary offline narrative fallback (`LLM_PROVIDER=none`) |
| **Optional LLM** | `riskweave.llm` + `explain/narrative_llm.py` | Natural-language prose synthesis over grounded `Insight` JSON (`ollama` / `anthropic` / `openai_compat`; the offline `FakeLLM` when disabled and in tests) | **STRICTLY NEVER.** Runs post-hoc on already-scored `Insight` JSON; fallback to deterministic template on any validator failure |

---

## 2. Prompt Templates (`code/config/prompts/`)

All prompts are file-versioned and hashed into `config_hash` on every `HypothesisSnapshot` and `Insight`:

1. **`narrative.v1.md`** — Synthesizes concise plain-English risk summary (`<= 120` words), `<= 5` key bullets, and explicit uncertainty summary with mandatory `[SIG-...]` bracket citations per sentence.
2. **`novel_label.v1.md`** — Written for naming `NOVEL_CANDIDATE` clusters, but **not called** by the current code. Novel labels are built deterministically from the cluster's entities and keywords.
3. **`link_adjudicate.v1.md`** — Written for judging borderline links, but **not called** by the current code.

---

## 3. Scoring Rules & Thresholds (`code/config/rules.yaml`)

- **Windows:** `lookback_days: 21`, `recent_days: 7`, `prior_days: 14`, `persistence_days: 14`, `baseline_days: 14`
- **Links:** `min_edge_confidence: 0.15`, `min_support_link: 0.30`, `semantic_floor: 0.18`, `semantic_span: 0.32`, `semantic_scale: 0.85`, `hop_decay: 0.75`, `max_hops: 4`
- **Log-odds weights:** `bias: -4.3`, `acc: 2.8`, `div: 1.2`, `indep: 0.4`, `pers: 0.9`, `trend: 1.6`, `ctrl: 1.1`, `spread: 0.4`, `impact: 1.4`, `counter: 2.0`, `k_acc: 2.0`, `counter_k: 1.5`
- **Thresholds:** `emerge: 0.74`, `watch: 0.30`, `investigate_mid: 0.50`, `downgrade: 0.50`, `downgrade_ticks: 3`, `close_days: 7`, `watch_expire_days: 5`, `rerais_delta: 0.15`, `rerais_min_new: 2`
- **Hard Gates (`G1–G6`):** `min_items: 3` (`w >= 0.10`), `min_types_emerging: 3` (`min_types_investigate: 2`; `CHANGE`/`BUSINESS_EVENT` excluded), `min_span_days: 3`, `max_single_share: 0.60`, `max_counter: 0.60`, non-derived signal count `>= 1`.
- **Novel Discovery:** `residual_max_link: 0.40`, `lookback_days: 14`, `min_size: 4`, `min_types: 3`, `min_span_days: 3`, `min_mass: 1.2`, `show_threshold: 0.60`, `louvain_seed: 42`, `stable_ticks: 3`.

---

## 4. Safeguards & Security Controls

1. **Citation & Grounding Validator (`explain/citation_validator.py`)**
   - Every sentence in an LLM narrative MUST contain at least one `[SIG-...]` citation referencing an ID present in `insight.evidence` or `insight.counter_evidence`.
   - Every date (`YYYY-MM-DD`), decimal/percentage number, and `CODE-TOKEN` identifier extracted from the LLM output must exist inside the serialized `Insight` JSON (`<= 2%` tolerance).
   - Rejects forbidden autonomous-action phrases (e.g., `"we have blocked"`, `"automatically blocked"`, `"auto-escalated"`, `"confirmed fraud"` when `review_status != CONFIRMED`).
   - A failed model call is retried once. A response that fails validation is not retried: it is audited (`LLM_OUTPUT_REJECTED`) and the deterministic template (`narrative_template.render`) is used.
2. **Prompt Injection Sanitization (`llm/sanitize.py` + `narrative_template.py`)**
   - Strips XML/delimiter injection characters (`<`, `>`) and wraps untrusted record titles/descriptions in `<record>...</record>` tags with character length caps (`500` chars/record, `24,000` chars prompt budget).
   - Redacts injected autonomous-command strings from untrusted evidence titles before rendering template bullets.
3. **Human-in-the-Loop Governance (`review/service.py`)**
   - Role checks (`analyst`, `reviewer`, `admin`; `viewer` is a read-only screen role that the API rejects on write calls). Roles come from request headers, which is demonstration identity, not authentication. Only `reviewer`/`admin` can `CONFIRM`, `APPROVE_ESCALATION`, `REOPEN`, or `PROMOTE_TO_TAXONOMY`.
   - Optimistic concurrency lock via `expected_version` / `If-Match` (`409 ConflictError` on stale version).
   - Required rationale for `DISMISS`, `CHALLENGE_EVIDENCE`, `ESCALATE`, `CONFIRM`, `REQUEST_INFO`, and four-eyes guard preventing self-approval of escalated alerts.
   - Permanent UI and API disclaimer (`"Decision support only. A risk professional must review before any action."`).
4. **PII Redaction & Log Masking (`ingest/pii.py` & `logging.py`)**
   - Masking at ingest of email addresses, US-format phone numbers, IBANs, Luhn-valid card numbers, and IPv4 addresses outside the RFC 5737 documentation ranges. Names, national identity numbers (such as SSNs), non-US phone formats and file paths are **not** masked. Configured API and LLM keys are redacted from application logs.
5. **Bitemporal Leakage Prevention & Guard Tests**
   - All per-tick queries filter strictly by `available_at <= sim_now`.
   - CI tests `T-DATA-04` (evaluation isolation), `T-DATA-05` (zero scenario ID/date hardcoding in core engines), and `T-SEC-01/02` (secret hygiene).

---

## 5. Advisory Risk Score & 7-Day Forecast (`explain/outlook.py`, `rules.yaml → outlook`)

Information for a person. It is computed on read, never stored, and **never feeds back into scores, gates, states or alerts**
(`test_outlook.py` checks that calling it changes nothing). No LLM, no randomness, no training on outcome data.

- **Likelihood:** the latest daily `p_mid` of the hypothesis.
- **Impact (0–1):** `0.35 × observed-impact feature + 0.35 × weight-averaged record severity + 0.30 × min(1, affected business processes / 4)`.
- **Score (0–100):** `100 × likelihood × impact × (1 − 0.4 × (1 − control weakness))`. Control weakness is the `ctrl` feature; it is
  assumed to be 0.5 (and labelled "assumed") for unmapped patterns. Bands: Critical ≥ 60, High ≥ 40, Medium ≥ 20, else Low.
- **Forecast:** Theil–Sen trend on log-odds of the last 7 daily scores, damped by 0.8 per day, with an 80% band from residual spread
  and slope interval. Only snapshots at or before `sim_now` are used. No forecast if the risk has not been re-scored for over 2 days.
- **Track record:** every past forecast on already-watched days is compared with what happened and with a "no change" baseline, and the
  result is shown next to the forecast. On version A at Day 70: 31 forecasts, average miss 9.8 points against 17.3 for "no change".
- **Limits:** synthetic data only, a small number of checks, and the weights above are judgement, not fitted. It is not evidence of
  accuracy on real data. For unmapped patterns the likelihood is cluster strength, not a calibrated probability.
