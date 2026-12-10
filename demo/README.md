# demo/: ShelfGuard

`demo/app/` is the ShelfGuard web app: a React + TypeScript UI (`frontend/`) served
by a FastAPI backend (`backend/`). It runs `usecase/usecase.yaml` and stores the
analyst's decisions. All the checking logic is in `blocks/`. The app adds none, and
nothing in `blocks/` or `usecase/` depends on it.

## Run it

Generate data first (`make data`) if `data/out/` is empty. On its first start the app
runs the pipeline once by itself.

**Production (one process, built UI):**

```bash
make app                    # npm ci + build if needed, then serve http://localhost:8000
# without make (Windows shown; use .venv/bin/python on macOS / Linux):
cd demo/app/frontend && npm ci && npm run build && cd ../../..
.venv/Scripts/python.exe -m demo.app.backend           # --host 0.0.0.0 --port 8000
```

**Docker (from the repo root):**

```bash
docker build -t shelfguard .
docker run --rm -p 8000:8000 -v shelfguard-state:/srv/runs shelfguard
```

The image generates the seed-42 data on its first start and never contains `.env`
or any `_key/` folder.

**Development (hot reload, two terminals):**

```bash
make app-dev     # API on :8000, reloads on Python changes
make app-web     # UI on http://localhost:5173, proxies /api to :8000
```

**Checks:** `make app-check` runs ruff, mypy (strict), the API tests and the UI type
check. `make check` includes the Python part.

## Pages

| Page | What you do there |
|---|---|
| **Overview** | What was deducted, what was not earned, what was filed automatically, what is with the analyst and what was recovered; where the disputable money is now; by reason and by retailer; the nine pipeline steps; ShelfGuard against TPM tooling. |
| **Analyst queue** | The lines the system will not decide alone, by value and deadline. Read why, the cited evidence and the draft pack, then **File dispute**, **Accept deduction** or **Put on hold** with a note. Keys: J/K move, F/A/H decide. |
| **All deductions** | Every line, filterable by finding, retailer and status, with the same detail panel. |
| **Disputes** | Everything filed, automatically or by the analyst. Record **Retailer credited** or **Retailer declined**, download a pack, export the list as CSV. |
| **Agreements** | Every agreement and amendment. When you open one from a finding's evidence, the cited sentence is highlighted. |
| **Run pipeline** | Choose a data set or generate one from a seed. Set the checking method, auto-file limit, dispute window, permission hook and injection guard, then watch the nine blocks run. |
| **Research & proof** | The scorecard, the comparisons and the decision note. |

## How it is built

| Part | What it does |
|---|---|
| `backend/main.py` | App factory. Serves the `/api` routes and the built UI (with a fallback route so links into the single-page app work). Adds GZip, CORS for the dev origin and security headers. API docs are at `/api/docs`. |
| `backend/runner.py` | One pipeline run at a time on a worker thread, with progress and a log the UI polls. A second start gets 409. |
| `backend/store.py` | SQLite (`runs/app/shelfguard.db`): an append-only decision log per data set, plus the latest results per data set as JSON (written atomically). |
| `backend/workflow.py` | Which actions each status allows: open → filed / accepted / held, filed → credited / declined, and reopen. The API returns 409 for any other action. |
| `backend/schemas.py` | Pydantic models for every request and response. Inputs are validated (422 on bad input). |
| `frontend/src/` | React 19 + react-router, strict TypeScript. `api/` is the typed client, `state/` holds data and toasts, `pages/` and `components/` are the UI. Light and dark themes. |

Every run is a dry run: nothing is sent to a retailer. Decisions carry the name
entered under **Signed in as**.

## Settings (environment variables, all optional)

| Variable | Default | What it does |
|---|---|---|
| `SHELFGUARD_USE_MODEL` | `false` | `true` lets runs use the model configured in `.env` (`MODEL_PROVIDER`…). While it is `false`, the app never calls a model, even if `.env` sets one. |
| `SHELFGUARD_HOST` / `SHELFGUARD_PORT` | `127.0.0.1` / `8000` | Where it listens. |
| `SHELFGUARD_DATA_ROOT` | `data` | The folder that holds the data sets (`data/out`, …). |
| `SHELFGUARD_DATASET` | `out` | The data set opened first. |
| `SHELFGUARD_STATE_DIR` | `runs/app` | Database, results and run records. |
| `SHELFGUARD_AUTORUN` | `true` | Run once on start if there are no results yet. |
| `SHELFGUARD_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated list of origins allowed to call the API. |
| `SHELFGUARD_COMPANY` | `Sunvale Consumer Products` | The company name shown in the UI and on packs. |
| `SHELFGUARD_LOG_LEVEL` | `info` | Server log level. |

## The one-file report

```bash
.venv/Scripts/python.exe demo/build_dashboard.py --data-dir data/out
# writes demo/out/shelfguard.html: a read-only snapshot you can email or attach
```
