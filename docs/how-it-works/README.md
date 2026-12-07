# How RiskWeave works

RiskWeave watches many weak signals about a bank's operations over time, notices when they add up to a developing risk,
shows the evidence, and leaves the decision to a person. This folder explains how every part of it does that.

All data is synthetic. Nothing here shows how the system would behave on real bank data.

## Pages, in reading order

| Page | What it answers |
|---|---|
| [1. Overview](01-overview.md) | What happens from a record arriving to a person deciding |
| [2. Data](02-data.md) | Where the data comes from and what is planted in it |
| [3. Ingestion and cleaning](03-ingestion-and-cleaning.md) | How records are read, cleaned, rejected and versioned |
| [4. Change over time](04-change-over-time.md) | How "unusual", "sustained", "burst" and "getting worse" are measured |
| [5. Knowledge graph](05-knowledge-graph.md) | How records are linked to systems and risk types |
| [6. Scoring and decisions](06-scoring-and-decisions.md) | Weights, factors, estimates, safety checks, states, new patterns |
| [7. Explanations and advice](07-explanations-and-advice.md) | What a raised risk shows, and the advisory features |
| [8. Review and audit](08-review-and-audit.md) | Who can decide what, and how it is recorded |
| [9. Screens](09-screens.md) | What each page of the web app is for |
| [10. Running it](10-running.md) | Starting it, settings, scripts, troubleshooting |
| [11. Testing and results](11-testing-and-results.md) | How it is checked and how well it does |
| [12. Limits and words](12-limits-and-glossary.md) | What it cannot do, and a glossary |

## Reference pages (generated from the code)

| Page | Contents |
|---|---|
| [HTTP API](reference-api.md) | Every endpoint and who may call it |
| [Settings and rules](reference-config.md) | Every environment setting, weight and threshold |
| [Code map](reference-code-map.md) | Every module with its purpose |

## Other documents in `docs/`

| Document | Use it for |
|---|---|
| [UNDERSTAND.md](../UNDERSTAND.md) | The same story in one plain-language file, with a worked example |
| [IMPLEMENTED.md](../IMPLEMENTED.md) | Checklist of what is and is not built, with test names |
| [DATA_DICTIONARY.md](../DATA_DICTIONARY.md) | Columns of the data files |
| [AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md](../AI_MODELS_PROMPTS_RULES_SAFEGUARDS.md) | Models, prompts and safeguards |
| [DECISIONS.md](../DECISIONS.md) | Why things were done the way they were |
| [TWO_PAGE_SUMMARY.md](../TWO_PAGE_SUMMARY.md), [ROADMAP.md](../ROADMAP.md) | Summary and next steps |

## Keeping this folder up to date

- The three reference pages are written by `code/scripts/build_docs.py`. After changing an endpoint, a setting, a rule
  or a module, run `make docs`. `make docs-check` reports pages that are out of date.
- The numbered pages are written by hand. When behaviour changes, change the page that describes it in the same commit:

| If you change | Update |
|---|---|
| `code/src/datagen/` | 2 |
| `ingest/` or `source_mappings.yaml`, `severity_maps.yaml` | 3 |
| `temporal/` | 4 |
| `graph/`, `semantic/` | 5 |
| `detection/` or `rules.yaml` | 6, then rerun the evaluation and update 11 |
| `explain/`, `llm/` | 7 |
| `review/`, `audit/` | 8 |
| `code/web/` | 9 |
