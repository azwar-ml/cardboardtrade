# Backend

> The FastAPI service behind the admin console. It holds the supplier, buyer and operations "agents", and shares one SQLite database with the Next.js app.
> Last verified against code: 2026-11-25

## What it is
The backend is a Python FastAPI app. The Next.js console in `frontend/` calls it for all agent work. Both programs read and write the same database file, `frontend/data/trade.db`. See [docs/architecture/shared-db.md](../docs/architecture/shared-db.md).

Each agent lives in its own folder under `backend/agents/`. Most agents have a router (`api.py`), a storage file, and some background code.

## How to start it
1. Create the settings file `backend/.env`. Copy the names from `backend/.env.example` and fill in your own values. Never commit `.env`.
2. Set `TRADE_DATA_DIR` to the same absolute folder the frontend uses. If you leave it empty, both use `frontend/data`.
3. Start it: `cd backend; .venv\Scripts\python run.py`.
   - `run.py` loads `backend/.env`, then runs uvicorn on `127.0.0.1:8000`.
   - Another way is `uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000` (see `docs/guides/RUNBOOK.txt`). `main.py` also loads `backend/.env`.
4. Check it: open `http://127.0.0.1:8000/health`.
5. Use one worker only. The background loops assume a single process.

Before starting a new deployment, use `python -m core.initialize` from this
directory with the shared `TRADE_DATA_DIR` set. It creates a fresh base schema or
backs up and upgrades existing SQLite data. The API startup migrations still
require an initialized database. Run the release initializer with services stopped.

## What happens at startup (`main.py` lifespan)
In this order:
1. **Migrations.** Each agent creates or updates its own tables: supplier discovery, qualification, catalog, stock, drafts, buyer foundation, buyer discovery, buyer RFQ, email workspace, buyer intent, buyer matching, operations. Export quotes is not in this list (see its README).
2. **Recovery mode check.** If `CARDBOARD_RECOVERY_MODE` is `1`, the app stops here. The routes work, but no recovery and no workers run.
3. **Recovery.** Jobs left "Running" from a crash are fixed: buyer RFQ, buyer intent, buyer matching, buyer scheduler, stock, catalog. Supplier discovery jobs still Queued or Running are marked Failed ("Service restarted"). Qualification jobs still Running are marked Failed.
4. **Workers and schedulers start.** Buyer matching worker, buyer intent worker, buyer discovery scheduler, stock worker, catalog worker, supplier discovery scheduler, qualification worker.
5. On shutdown, the tasks are cancelled.

## The two worker styles
- **Queue workers.** A loop that polls a jobs table and does the next queued job. Used by qualification, catalog, stock, buyer intent and buyer matching (`worker()` in each `workflow.py` or `service.py`).
- **Schedulers.** A loop that wakes up, checks whether saved admin settings say something is due, and starts a run. Used by supplier discovery (`scheduler()`, checks every 5 seconds) and buyer discovery (`register()` in `scheduler.py`).

Some routes also use FastAPI `BackgroundTasks` (for example in buyer matching).

## Routers mounted in `main.py`
"Admin" means a signed-in, active admin. "Admin to write" means any signed-in user may read (GET), only admins may write.
| Prefix | Module | Guard |
|---|---|---|
| `/api/v1/discovery` | `agents/supplier_discovery/api.py` | admin (with origin check on writes) |
| `/api/v1/supplier-onboarding` | `agents/supplier_discovery/onboarding.py` | public application submission; admin review |
| `/api/v1/supplier-portal` | `agents/supplier_discovery/portal.py` and `workspace.py` | public account activation, supplier session or admin, depending on the route |
| `/api/v1/qualification` | `agents/supplier_qualification/api.py` | admin |
| `/api/v1/catalog` | `agents/supplier_catalog_intake/api.py` | admin |
| `/api/v1/stock` | `agents/supplier_stock_monitor/api.py` | admin |
| `/api/v1/stock/drafts` | `agents/supplier_stock_monitor/drafts.py` | admin |
| `/api/v1/stock/email-workspace` | `agents/supplier_stock_monitor/email_workspace.py` | admin |
| `/api/v1/stock/workflow-console` | `agents/supplier_stock_monitor/workflow_console.py` | admin |
| `/api/v1/stock-hooks` | `agents/supplier_stock_monitor/api.py` (`webhooks`) | none by cookie; the Resend webhook checks its own signature |
| `/api/v1/buyer-discovery` | `agents/buyer_discovery/api.py` | admin to write, any signed-in user to read |
| `/api/v1/buyer-rfq` | `agents/buyer_rfq/api.py` | admin to write, any signed-in user to read |
| `/api/v1/buyer-intent` | `agents/buyer_intent/api.py` | signed-in user with buyer read permission; some routes need review or admin |
| `/api/v1/buyer-matching` | `agents/buyer_matching/api.py` | same as buyer intent (it imports those checks) |
| `/api/v1/operations` | `agents/operations/api.py` | admin |
| `/api/v1/operations` (legacy) | `agents/operations/legacy.py` | admin, plus the database identity header |
| `/api/v1/export-quotes` | `agents/export_quotes/api.py` | admin (the buyer intent check) |

Routes defined directly in `main.py`, with no sign-in needed:
- `GET /health` shows status, process id, database fingerprint, and whether the schedulers and workers are running.
- `GET /runtime/email-operations` shows a contract number and recovery mode.
- `GET /api/v1/agents` lists the agents. Entries for the supplier and buyer agents are marked as implemented. Entries contain descriptive metadata without demonstration metrics.

Other things in `main.py`: a CORS rule that allows only `GET` from `localhost:3000` and `127.0.0.1:3000`; body-size limits for catalog and stock uploads; and an `X-Trade-Database` header on every response with the database fingerprint.

## Sign-in and roles
- The Next.js app signs users in and sets a cookie called `cp_session`. It stores a row in the `sessions` table (token, user id, expiry).
- The backend does not sign anyone in. Each request's guard looks up the cookie in `sessions`, joins `users`, and needs `active=1` and a future expiry.
- The main guard is `admin()` in `agents/supplier_discovery/api.py`. It returns 401 with no or expired session, 403 for non-admins, and for writes it checks the `Origin` header against `DISCOVERY_ADMIN_ORIGINS` (default: localhost:3000).
- Other copies of the guard exist: `buyer_discovery/api.py` and `buyer_rfq/api.py` (read for any user), and `buyer_intent/api.py` (`user`, `reviewer`, `admin`, which use the role rules in `buyer_foundation/permissions.py`). Buyer matching and export quotes use the buyer intent versions.

## Shared helpers
| Helper | Where | What it gives other modules |
|---|---|---|
| Database access | `agents/supplier_discovery/storage.py` | `database_path()`, `connection()`, `database_fingerprint()`, `now()`, `key()` and the supplier discovery tables |
| Gemini client | `agents/supplier_qualification/gemini.py` | Model choice, keys by workload, quota checks |
| Buyer foundation | `buyer_foundation/` | Shared buyer data shapes, workflow event log, permissions, prompts, provider adapters |
| Operations guard | `agents/operations/api.py` | `enforce_action` and `enforce_configuration`. See [the Operations context file](agents/operations/context/enforcement-helpers.md) |

## Scripts in the backend folder
| File | What it is |
|---|---|
| `run.py` | Starts the service on 127.0.0.1:8000 |
| `migrate_sqlite.py` | Takes a backup of a database, adds the `enquiries` and `login_attempts` tables and the supplier discovery schema, imports an old `requests.json` if present, then checks row counts and rolls back on mismatch. Usage: `python migrate_sqlite.py <path to trade.db>` |
| `catalog_qa.py` | Builds a disposable demo database for catalog QA. Refuses unless `TRADE_DATA_DIR` is a folder named `.qa-...` |
| `stock_qa.py` | The same for the stock monitor. Needs a folder named `.qa-stock-...` |
| `verify_buyer_connection.py` | Read-only check. It uses an existing admin session to call buyer discovery on port 8000 and 3000. It reads a session token from the live database (the token is not printed) |
| `storage/` | Leftover empty folders from Crawlee (`key_value_stores`, `request_queues`). Nothing in the code reads them. `requirements.txt` still lists `crawlee`, and some modules import it |

## Two files that are not live agents
- `agents/workflow.py` is only a type (a `WorkflowAdapter` protocol) for future LangGraph work. Nothing imports it.
- `agents/catalog_metadata.py` holds the agent names and descriptions for `/api/v1/agents`. Operational dashboards use their authenticated service endpoints for actual counts.

## Running only some agents (env switches)
All switches default to "everything", so nothing changes unless you set them. Code lives in `core/` (see [core/README.md](core/README.md)).
- `CARDBOARD_SERVICES`: which agents' routes are mounted.
- `CARDBOARD_WORKERS`: which background workers start. A worker's start-up recovery runs only if that worker is enabled.
- `CARDBOARD_RUN_MIGRATIONS=0` and `CARDBOARD_RUN_RECOVERY=0`: skip migrations or recovery. `python -m core.migrate` (from `backend/`) runs the migrations on their own.
- `CARDBOARD_CORS_ORIGINS`, `HOST`, `PORT`, `TRADE_DEPLOYMENT_ID`: see `.env.example`.
- Health: `/livez` is always 200. `/readyz` checks the database and that every enabled worker is still running (503 if not). `/health` is unchanged.

## Settings (env var names)
Names only. Values go in `backend/.env`. Names below marked "(code only)" are read by the code but are not in `.env.example`.

| Group | Names |
|---|---|
| Database | `TRADE_DATA_DIR` |
| Runtime | `CARDBOARD_RECOVERY_MODE` (code only) |
| Supplier discovery | `DISCOVERY_SEED_URLS`, `DISCOVERY_ALLOWED_DOMAINS`, `DISCOVERY_SEARCH_PROVIDER`, `DISCOVERY_SOURCE_POLICY`, `DISCOVERY_MAX_PAGES`, `DISCOVERY_SCHEDULE_SECONDS`, `DISCOVERY_SCHEDULE_PRODUCT`, `DISCOVERY_SCHEDULE_CITY`, `DISCOVERY_SCHEDULE_KEYWORDS`, `DISCOVERY_ADMIN_ORIGINS`, `DISCOVERY_MONTHLY_SEARCH_LIMIT`, `DISCOVERY_RESERVED_SEARCHES`, `DISCOVERY_SEARCH_CACHE_SECONDS`, `DISCOVERY_TEST_MODE` (code only) |
| Search provider | `SERPAPI_API_KEY` |
| Gemini (AI) | `GEMINI_API_KEY_1`, `GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`, `GEMINI_MODEL`, `GEMINI_API_VERSION`, `GEMINI_QUOTA_REVIEWED_AT`, `QUALIFICATION_ADDITIONAL_AI_ENABLED`, `QUALIFICATION_MAX_JOB_USD` |
| Email (Resend) and stock | `RESEND_API_KEY`, `STOCK_MAIL_FROM`, `STOCK_REPLY_TO`, `STOCK_EMAIL_MODE`, `STOCK_ENVIRONMENT`, `STOCK_RESEND_DOMAIN_VERIFIED`, `STOCK_LIVE_SEND_AUTHORIZATION`, `STOCK_INBOUND_AUTHORIZED`, `STOCK_WEBHOOK_SECRET`, `STOCK_TRUSTED_AUTHSERV_ID`, `STOCK_REQUIRE_MALWARE_SCAN` |
| Buyer discovery | `BUYER_DISCOVERY_SEARXNG_URL`; code only: `BUYER_DISCOVERY_LIVE_ENABLED`, `BUYER_DISCOVERY_AI_AUTHORIZED`, `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED`, `BUYER_SEARCH_PROVIDER`, `BUYER_CRAWLEE_ENABLED`, `BUYER_EMAIL_MODE` |
| Buyer intent and matching | code only: `BUYER_INTENT_AI_AUTHORIZED`, `BUYER_MATCH_AI_AUTHORIZED` |
| Catalog | code only: `CATALOG_ALLOW_DEMO_INPUT` |

Email live-send is off by default. Real sending needs several of the stock settings set on purpose.

## Agent READMEs
Each module has its own README (some may still be in progress).
- [supplier_discovery](agents/supplier_discovery/README.md)
- [supplier_qualification](agents/supplier_qualification/README.md)
- [supplier_catalog_intake](agents/supplier_catalog_intake/README.md)
- [supplier_stock_monitor](agents/supplier_stock_monitor/README.md)
- [buyer_discovery](agents/buyer_discovery/README.md)
- [buyer_rfq](agents/buyer_rfq/README.md)
- [buyer_intent](agents/buyer_intent/README.md)
- [buyer_matching](agents/buyer_matching/README.md)
- [operations](agents/operations/README.md)
- [export_quotes](agents/export_quotes/README.md)

Tests are described in [tests/README.md](tests/README.md).

## Known gaps
- Three slightly different `admin` checks exist. Only the discovery one checks the request origin.
- The export quotes tables need a manual migration step that is not part of startup.
- The CORS rule allows `GET` only, so browser calls to write routes must go through the Next.js proxy (which is how the console works).
- `agents/workflow.py` is unused.
