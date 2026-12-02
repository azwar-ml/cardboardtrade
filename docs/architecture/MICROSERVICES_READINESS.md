# Microservices readiness review

> Review date: 2026-11-29. Built from four code audits (supplier agents, buyer agents, backend platform, frontend), a `/code-review` of the uncommitted changes, and the [code graph](code-graph.md). This document says what stops us from running the agents as separate services on several servers, and in what order to fix it. It does not replace the [target design](TARGET_SYSTEM_DESIGN.md) or the [three-server plan](THREE_SERVER_GROWTH_PLAN.md). It is the step-by-step path from today's code to them.

## Short answer

Today the system **cannot** run on more than one server. There are three hard reasons:

1. **One SQLite file.** All 10 agents and the Next.js app read and write `frontend/data/trade.db`. SQLite allows only one writer at a time, and the file can't be shared safely across machines.
2. **Agents are tangled together.** Every agent imports code from 3 to 6 other agents, and many read other agents' tables directly. The shared database connection and login check live inside `supplier_discovery`, and the Gemini gateway lives inside `supplier_qualification`.
3. **Background work assumes one process.** Workers start inside the API process. Several claim jobs without checking that nobody else took them. On every start, each process marks all "Running" jobs as failed, which would kill the jobs another server is running.

The 2026-11-29 work fixes the parts that can be fixed without changing the database. It adds a per-process switch for which agents run, safe job claims, health checks, a shared `backend/core` package, and one shared deployment ID. After it, we can run **several processes on one machine**, each with its own role. Running on **several machines** needs PostgreSQL (Stage 2).

## How the agents depend on each other (2026-11-29)

| Agent | Imports code from |
|---|---|
| supplier_discovery | operations, supplier_catalog_intake, supplier_stock_monitor |
| supplier_qualification | operations, supplier_discovery |
| supplier_catalog_intake | operations, supplier_discovery, supplier_qualification |
| supplier_stock_monitor | buyer_intent, buyer_rfq, operations, supplier_catalog_intake, supplier_discovery, supplier_qualification |
| buyer_discovery | operations, supplier_discovery, supplier_qualification |
| buyer_intent | buyer_rfq, operations, supplier_discovery, supplier_qualification |
| buyer_rfq | buyer_matching, operations, supplier_catalog_intake, supplier_discovery, supplier_stock_monitor |
| buyer_matching | buyer_intent, operations, supplier_discovery, supplier_qualification, supplier_stock_monitor |
| export_quotes | buyer_intent, buyer_matching, operations |
| operations | buyer_matching, supplier_discovery, supplier_stock_monitor |

Most of these links are for four shared things: the DB connection, the admin check, the Gemini gateway and the policy check `enforce_action`. Moving those into `backend/core` removes most of the links. The rest are real business links, for example "matching needs verified stock". Those must become API calls or events.

Database tables read across agents (examples):
- `buyer_matching` reads `catalog_products`, `catalog_rows`, `vendors`, `stock_watch`, `stock_messages`, `stock_proposals` and `supplier_catalog_stock_links`.
- SQL triggers in `buyer_intent` and `buyer_matching` write buyer tables when `enquiries`, `sendout_messages` or `vendors` change.
- `supplier_discovery/portal.py` writes `buyer_match_events`.
- The frontend writes `enquiries`, `discovery_leads`, `users`, `sessions`, `login_attempts`, `settings`, `uploads`, `items`, `sendouts`, `sendout_messages`, `buyers`, `contacts`, `vendors`, `freight_lanes` and `origins` directly.

## Proposed service split

This keeps the three roles from the [three-server plan](THREE_SERVER_GROWTH_PLAN.md). Each role can have more than one copy later.

| Service | Agents | Owns these tables (writes) | Notes |
|---|---|---|---|
| **storefront** (Next.js) | public site, console UI | none, once Stage 3 is done | Calls the APIs. Today it still writes SQLite directly. |
| **research** | supplier_discovery (crawl part), buyer_discovery, buyer_intent (signal scan) | `discovery_*`, `buyer_discovery_*`, research evidence | Talks to the internet. Never approves anything. |
| **trade-ops API** | supplier_qualification, catalog_intake, stock_monitor, buyer_rfq, buyer_matching, export_quotes, operations | everything else | The only service that changes business data after review. |
| **trade-ops workers** | the background workers of the agents above | same as trade-ops | Same code as the API, started with `CARDBOARD_SERVICES` set to none and `CARDBOARD_WORKERS` set. |

## Stages

### Stage 0: stop double-running and make roles possible (done 2026-11-29)

- `backend/core/` holds the shared DB connection, the env-first secret reader and the deployment ID. The old import paths still work.
- `CARDBOARD_SERVICES`, `CARDBOARD_WORKERS`, `CARDBOARD_RUN_MIGRATIONS` and `CARDBOARD_RUN_RECOVERY` choose what each process runs. With none of them set, it behaves exactly as before. See [backend/core/README.md](../../backend/core/README.md).
- Migrations can run once as a deploy step: `python -m core.migrate`.
- Jobs are claimed with `UPDATE … WHERE status='Queued'`, so two workers can't take the same job.
- Health checks are `/livez` (the process is up) and `/readyz` (the DB answers and every enabled worker is alive).
- `TRADE_DEPLOYMENT_ID` replaces the "same DB file path" check between the frontend and backend, so they can run on different hosts.
- The frontend has one proxy helper. Each backend service can have its own URL (`BACKEND_URL_<SERVICE>`).

### Stage 1: one machine, several processes

Run one migration process, one or more API processes with `CARDBOARD_WORKERS` set to none and `CARDBOARD_RUN_RECOVERY=0`, and one worker process with `CARDBOARD_RUN_RECOVERY=1`. This already separates crawling and AI load from the console API.

Still needed:
- **Job leases.** Add `locked_by` and `heartbeat_at` to job tables, and let recovery reset only jobs whose heartbeat is old. This lets more than one worker process run.
- **Move `BackgroundTasks` jobs into job tables**, so the worker picks them up. Today they run inside the API process (`buyer_discovery`, `buyer_intent`, `buyer_matching`, `supplier_discovery`, `supplier_qualification`).
- **Shorten long write locks.** The stock monitoring cycle and catalog validation hold `BEGIN IMMEDIATE` for a long time. With several processes, others then get "database is locked".
- **Share the Gemini quota through the DB**, not the in-process `PROVIDER_LOCK`.

### Stage 2: PostgreSQL (needed before a second machine)

> **Decided 2026-12-02 (D-011):** PostgreSQL is the target database. Order of work: finish and validate the whole product locally on SQLite first, then do this stage, then host on the [three-server plan](THREE_SERVER_GROWTH_PLAN.md).

- About 136 `BEGIN IMMEDIATE`, 72 `INSERT OR REPLACE/IGNORE`, 31 `json_*` functions, 30 SQLite date functions, 37 `lastrowid` and 25 `PRAGMA` uses must be rewritten. Do it behind a small DB layer in `backend/core`, one agent at a time.
- Replace the 15 places that create tables with one versioned migration tool.
- Give each service its own DB user and schema, so research cannot write trade tables.
- Move files (RFQ originals, catalog sources, stock attachments, outbox, backups) from the local `data/` folder to object storage. All of them go through one `storage_root()`-style helper first.

### Stage 3: separate the services across machines

- Move the frontend's direct table writes behind backend APIs: login and sessions, enquiries, uploads, sendouts, the discovery link, settings and admin pages. After that the frontend no longer opens the DB.
- Replace cross-agent table reads and SQL triggers with events through an outbox table, or with small read APIs (for example, a "verified offers" read model for matching).
- Put a gateway or load balancer in front, with rate limits on the public enquiry form and login.

## Issue register (2026-11-29)

Verification on 2026-11-30, after all changes were merged: backend `pytest tests -q` gave **507 passed, 0 failed**. The baseline before the changes was 422 passed, 2 failed, and `test_export_quotes.py` couldn't be collected. Frontend `npx tsc --noEmit` and `npm run lint` are clean. Nothing has been checked in a running app or a browser yet.

Later results (2026-12-01 acceptance run) are in [ACCEPTANCE_REPORT_2026-12-01.md](ACCEPTANCE_REPORT_2026-12-01.md).

Status: **Fixed** = changed and tested today. **Open** = recorded in [OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md) or the stage list above. The executors' final reports are in [docs/log/2026-11-29.md](../log/2026-11-29.md).

### Business-logic issues

| # | Issue | Where | Status |
|---|---|---|---|
| B1 | The admin draft send ignored do-not-contact, opt-out and bounce state | `supplier_stock_monitor/drafts.py`, `email_workspace.py` | Fixed |
| B2 | One "unsubscribe" footer or a partial refusal declined every open stock request, and the reply's stock figures were lost | `supplier_stock_monitor/workflow.py` | Fixed |
| B3 | Active suppliers became ineligible when the discovery page never said "Pakistan" | `supplier_stock_monitor/domain.py` | Fixed |
| B4 | Approving a small stock update removed the portal stock's verification | `supplier_discovery/portal.py` | Fixed |
| B5 | The "buyers outside Asia" rule was checked only in buyer discovery, not in RFQ, matching, quotes or frontend sendouts | buyer_rfq, buyer_matching, export_quotes, `lib/trade/match.ts` | Fixed |
| B6 | International buyer discovery saved box makers (competitors) as buyers | `buyer_discovery/candidates.py` | Fixed |
| B7 | Buyer discovery saved almost no leads, because country came only from JSON-LD | `buyer_discovery/jobs.py` | Fixed |
| B8 | Extra charges on a quote had no currency (PKR added as USD) | `export_quotes/pricing.py` | Fixed |
| B9 | Follow-up emails were scheduled from the previous send time | `supplier_stock_monitor/communications.py` | Fixed |
| B10 | Two Urdu-script supplier names merged automatically (both became an empty key) | `supplier_discovery/storage.py` | Fixed |
| B11 | Production created sales users with the password `sales123` | `frontend/lib/trade/seed.ts` | Fixed |
| B12 | Anyone could lock the admin out, or guess passwords without limit | `frontend/lib/trade/auth.ts` | Fixed 2026-12-01. `X-Forwarded-For` is trusted only with `TRUSTED_PROXY_HOPS`. The hard lock applies only to a trusted address, with a per-email slow-down otherwise. Unknown emails use a dummy scrypt check. |
| B13 | Export records can be approved by the person who created them | `export_quotes` | Open |
| B14 | A freight quote for another destination or product can be attached to a shortlist | `export_quotes/api.py` | Open |
| B15 | Buyers with status `prospect` get sendouts | `lib/trade/match.ts` | Open |

### Multi-server blockers

| # | Issue | Status |
|---|---|---|
| M1 | Shared SQLite file | Open (Stage 2) |
| M2 | Every start fails all other processes' running jobs | Partly fixed (can switch off per process). Leases are Stage 1. |
| M3 | Four workers claim jobs without a guard | Fixed |
| M4 | The frontend and backend compare local DB file paths | Fixed (`TRADE_DEPLOYMENT_ID`) |
| M5 | Gemini keys were read only from the `.env` file, not from the environment | Fixed |
| M6 | In-process state: `running_jobs`, `cycle_lock`, `PROVIDER_LOCK`, scheduler state | Open (Stage 1) |
| M7 | Files on local disk | Open (Stage 2) |
| M8 | The frontend writes 15+ tables directly | Open (Stage 3) |
| M9 | A fresh data folder crashed startup | Fixed |

### Scalability issues

| # | Issue | Status |
|---|---|---|
| S1 | Matching recomputes all offers for every job on every list and summary | Fixed 2026-12-01: `/jobs` went from 51.7 s to 3.6 s, and the export-quotes list from 251 s to about 3 s (synthetic 5k products) |
| S2 | Catalog validation reloads all products per row inside the write lock | Fixed |
| S3 | Supplier duplicate check scanned all leads per save | Fixed |
| S4 | Buyer duplicate check scans all leads and buyers per save | Partly fixed: SQL prefilter, 407 to 295 ms at 20k leads. Still O(N) (OQ-032). |
| S5 | Missing indexes on job status and other hot columns | Fixed |
| S6 | The stock monitoring cycle runs about 4 queries per watch under one write lock | Open. Measured 650 ms and 12.5k SQL at 2,000 watches (OQ-037). |
| S7 | `qualification_prices` is loaded whole for each job | Fixed 2026-12-01: SQL filter and paged list, compare 62 to 17 ms |
| S8 | RFQ upload parses files on the async event loop | Open |
| S9 | Event and audit tables are never pruned | Open (OQ-019) |
