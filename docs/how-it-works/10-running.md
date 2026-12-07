# 10. Running it

[Index](README.md) · [Next: testing and results](11-testing-and-results.md)

All commands run from the repository root.

## With Docker

```bash
docker build -t riskweave .
```

```bash
docker run --rm -p 8080:8080 --env-file .env.example riskweave
```

Open `http://localhost:8080`. With `.env.example`, the app replays to 2026-10-16 in the background after starting;
`/health` answers meanwhile.

## Without Docker

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r code/requirements.txt
```

```bash
cd code/web && npm ci && npm run build && cd ../..
```

```bash
DB_PATH=var/riskweave.db PYTHONPATH=code/src uvicorn riskweave.main:app --host 0.0.0.0 --port 8080
```

For web development, `cd code/web && npm run dev` serves the screens with live reload and forwards `/api` to port 8080.

## Make targets

| Target | Does |
|---|---|
| `make data` | Regenerate data versions A to E and check them |
| `make test` | Run all tests |
| `make run` | Start the server with reload |
| `make eval` | Write the evaluation report |
| `make stress` | Replay the data delivered the messy way |
| `make web` | Build the screens |
| `make docker` | Build the image |
| `make docs`, `make docs-check` | Rebuild or check the reference pages |
| `make selfcheck` | The organisers' submission check (needs `.github/` from the repository) |

## Settings

All names and defaults are in [settings and rules](reference-config.md). The ones most often changed: `DB_PATH`,
`AUTO_RUN_TO`, `DATASET_DIR`, `SIM_START`, `SIM_END`, `API_KEYS`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_SEND_ALLOWED`.
Put real keys only in `.env`. Do not put `#` comments after values; Docker reads them as part of the value.

To run another data version:

```bash
DB_PATH=var/null.db DATASET_DIR=code/data/versions/D_null/synthetic PYTHONPATH=code/src uvicorn riskweave.main:app --port 8080
```

For data covering other dates, set `SIM_START` and `SIM_END` to match; records outside the range are set aside.

## Troubleshooting

| Symptom | Do |
|---|---|
| Port 8080 in use | `docker run -p 8081:8080 ...` |
| Database cannot be opened outside Docker | Set `DB_PATH` to a writable file such as `var/riskweave.db` |
| Screens are empty | The timeline is at day 0: press Play, +7 days or End |
| A record you added changes no score | Scores update at the next day step |
| Review button is disabled | Check the role, whether a note is needed, and whether the risk is closed |

## How the pieces run

One process serves the API and the built screens. A replay step holds a lock; live writes wait for it; readers get a
frozen copy of the graph. Open screens refresh from a server-sent event stream.
