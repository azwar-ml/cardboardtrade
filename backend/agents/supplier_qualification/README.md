# Supplier Qualification

> Checks whether a supplier lead looks real, using saved and fetched public evidence, and collects market price references. Also holds the shared Gemini AI layer used by many agents.
> Last verified against code: 2026-12-01

## What it does
An admin (or the background queue) runs an "evaluation" on a supplier lead found by supplier discovery. The module compares what the lead claims (name, city, contact, products) with the evidence it has, and marks each of 8 categories as Supported, Partially Supported, Conflicting or Unverified. It can optionally fetch web pages and ask Gemini to point out quotes. It can also collect market prices and compare them. Every result waits for an admin review. The AI never decides anything on its own.

This folder also contains `gemini.py` and `gemini_schemas.py`. Other agents (buyer discovery, buyer intent, buyer matching, catalog intake, stock monitor) import them. See [context/gemini-gateway.md](context/gemini-gateway.md).

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes |
| `workflow.py` | Job creation, the 3-step job graph (collect, evaluate, persist), the queue worker |
| `research.py` | Optional web search and page fetching, price extraction rules |
| `verification.py` | Rule-based checks of the 8 categories (no AI) |
| `comparison.py` | Price comparison maths |
| `models.py` | Data shapes: evidence, claims, price references, compare request |
| `gemini.py` | Shared Gemini layer: keys, model choice, quota, budget, cache, usage |
| `gemini_schemas.py` | Small flat output formats sent to Gemini and the code that reads them back |
| `storage.py` | Creates the `qualification_*` tables |

## API routes
Prefix: `/api/v1/qualification`. Guard: `admin` (every route, set on the router).
| Method + path | Purpose |
|---|---|
| GET `/summary` | Counts, AI usage (last 100), AI configuration, quota-block reason, automation settings |
| GET `/suppliers` | Pending/reviewed leads with their latest evaluation |
| POST `/suppliers/{lead_id}/evaluate` | Start an evaluation (returns 202) |
| GET `/jobs`, GET `/jobs/{job_id}` | List (last 100) and read evaluations |
| POST `/jobs/{job_id}/review` | Admin decision on a finished evaluation |
| POST `/automation` | Turn the automatic queue on or off, set batch size 1 to 5 |
| POST `/market/research` | Start a market price research job (202) |
| GET `/market/prices?limit=&offset=` | List saved price references, newest first, one page at a time (default `limit` 5000, max 20000, `offset` 0). The reply still has `items` and also `total`, `limit`, `offset` |
| POST `/market/prices` | Admin saves a price reference with proof |
| POST `/market/compare` | Compare saved prices with a requested specification. Only prices of the same packaging type (plus prices with no type) are loaded, so other types are no longer listed under `excluded` |

## Background work
`workflow.worker` runs forever and wakes every 30 seconds (`queue_tick`). If automation is on, it queues up to `batch_size` evaluations for leads in "Pending Review" that have no current report. These use saved evidence only: no AI, no web research. Then it runs queued jobs. `backend/main.py` starts the worker at startup. At startup it also marks any job left "Running" as Failed ("Service restarted"). Manual jobs run as FastAPI background tasks.

## Data it owns
Created inline by `storage.migrate()`: `qualification_jobs`, `qualification_evidence`, `qualification_prices`, `qualification_ai_cache`, `qualification_ai_usage`, `qualification_settings`, `qualification_ai_controls`. The first time it runs it makes a backup copy of the database next to it (`trade.db.pre-qualification.bak`).

It **reads**: `discovery_leads`, `discovery_sources`, `discovery_activity` (writes a review note there), and uses discovery's search, page fetching and safety helpers.

## Settings (env vars)
Read from `backend/.env` on every call (not cached at startup).
| Name | What it controls |
|---|---|
| `GEMINI_API_KEY_1`, `_2`, `_3` | Keys for the supplier, market and additional AI jobs |
| `QUALIFICATION_ADDITIONAL_AI_ENABLED` | Turns on the third (additional) AI job. Default false |
| `GEMINI_MODEL` | Optional exact model name |
| `GEMINI_API_VERSION` | `v1` or `v1beta` (default `v1beta`) |
| `GEMINI_QUOTA_REVIEWED_AT` | Time stamp that lets AI resume after a quota block |
| `QUALIFICATION_MAX_JOB_USD` | Per-job cost cap (default 0.03) |

## Connections
- **Uses:** `supplier_discovery` (leads, search, safe page fetch, extraction, admin guard), `operations` (approval gate for reviews and for turning automation on), Gemini (Google), LangGraph.
- **Used by:** `buyer_discovery`, `buyer_intent`, `buyer_matching`, `supplier_catalog_intake`, `supplier_stock_monitor` (all import `gemini.py`). Catalog intake also reads `qualification_jobs` to show verification status. `main.py`, `operations`.

## Console UI
- `frontend/components/console/SupplierQualification.tsx` (calls `/api/console/qualification/*`)
- `frontend/components/console/SupplierPublicEvidence.tsx` (shows supplier public evidence and a link to qualification)

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_qualification.py` | Evaluation flow, evidence rules, prices, comparison |
| `backend/tests/test_gemini_workloads.py` | Key slots, quota block, budgets, probes |
| `backend/tests/test_flat_gemini_schemas.py` | The flat Gemini output formats |
| `backend/tests/test_automation.py` | Automatic queue behaviour (shared with discovery) |
| `backend/tests/verify_qualification_live.py` | Live script (real calls). Run by hand only |
| `backend/tests/run_real_qualification_demo.py` | Live demo script. Run by hand only |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_qualification.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/gemini-gateway.md](context/gemini-gateway.md) | Shared Gemini layer, keys, quota, budget |
| [context/supplier-research-evaluation.md](context/supplier-research-evaluation.md) | Research and the evaluation job |
| [context/verification-review.md](context/verification-review.md) | Rule checks and admin review |
| [context/market-prices.md](context/market-prices.md) | How price references are found and saved |
| [context/price-comparison.md](context/price-comparison.md) | The comparison maths |

## Performance notes (2026-12-01)
Price rows are no longer all loaded for each job or comparison. `workflow.load_prices` reads only the rows that job needs (its own evidence pages, and the requested packaging type) and the list endpoint is paged. A manual benchmark is in `backend/tests/bench_perf.py`; the checks are in `tests/test_perf_qualification.py`.

## Known gaps

Related open questions: OQ-001, OQ-009, OQ-019, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The AI "additional" job (key 3) sits behind a switch that is off by default. Its real-world use is not proven here.
- `.env.example` says keys 4 to 15 are unused, but other modules (catalog intake, stock monitor) accept slots 1, 2 and 4 to 15 through their own settings. The mismatch is confusing.
- Buyer discovery, buyer intent and buyer matching all use key 1 (the "supplier" key), so they share its quota with supplier evaluation.
- `POST /market/prices` and `POST /market/compare` do not record which admin made the call.
- The usage table keeps old rows forever and the summary only shows the last 100.

## Hardening notes (2026-11-29)
- `queue_tick` now filters out leads that already have a queued, running or current completed report inside the SQL query. Before, it read the first 500 pending leads and then skipped the finished ones, so newer leads could wait forever.
- New index `qualification_jobs(lead_id,status)`.
- Tests: `tests/test_hardening_batch_b.py`.
