# CLAUDE.md — Cardboard Package · Trade

You own this codebase. Keep it navigable, tested and documented. Start with [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md), the shared, curated knowledge base for all coding assistants. This file holds Claude-specific navigation and working rules. Details live in each module's `README.md` and its `context/` folder. Chat histories are not automatically shared across tools; only verified facts and accepted decisions belong in the shared context.

## What this is
- A B2B export trading platform for cardboard and paper packaging, run from Lahore. Suppliers are verified Pakistani companies. Buyers are bulk purchasers in Gulf (GCC) countries, the USA and the EU (D-008). Pricing is a 7–12% gross margin after all door-to-door costs (D-009, D-010). PostgreSQL is the target database once the product is complete locally (D-011). See `PROJECT_CONTEXT.md` for current eligibility and implementation status.
- There are two apps: `frontend/` (Next.js website plus internal console) and `backend/` (FastAPI running 10 AI agents).
- Both apps share **one SQLite file**: `frontend/data/trade.db` (`TRADE_DATA_DIR` can move it).

## Tech stack
| Layer | Tech |
|---|---|
| Backend | Python 3.9 (`backend/.venv`), FastAPI and uvicorn, raw `sqlite3` (no ORM), LangGraph, `google-genai` (Gemini), httpx, crawlee/BeautifulSoup, rapidfuzz, openpyxl, pypdf, pytest |
| Frontend | Next.js ^16.4 (Turbopack), React 19, TypeScript 5, Tailwind v4, better-sqlite3, exceljs, nodemailer, motion, lucide-react, Playwright (QA scripts) |
| External | Gemini, SerpApi/DuckDuckGo, optional SearXNG, Resend email; activation varies by workflow and configuration |
| OS / shell | Windows, PowerShell |

## Navigation
| Area | Path | Start with |
|---|---|---|
| Shared knowledge | `PROJECT_CONTEXT.md` | Current decisions and status, with links to as-built and proposed architecture |
| Docs hub | `docs/` | [docs/architecture/overview.md](docs/architecture/overview.md) |
| Shared database | `frontend/data/trade.db` | [docs/architecture/shared-db.md](docs/architecture/shared-db.md) |
| Backend app (routers, workers, auth) | `backend/main.py`, `backend/run.py` | [backend/README.md](backend/README.md) |
| Shared backend code (DB, secrets, service roles, migrations) | `backend/core/` | [backend/core/README.md](backend/core/README.md) |
| Multi-server readiness and issue register | `docs/architecture/MICROSERVICES_READINESS.md` | read before any scaling or deploy work |
| Latest product acceptance and owner decisions | `docs/architecture/ACCEPTANCE_REPORT_2026-12-02.md` (benchmarks: `ACCEPTANCE_REPORT_2026-12-01.md`) | QA runs use `CARDBOARD_DISABLE_PROVIDERS=1` on a DB copy |
| Containers and per-role deploy | `deploy/`, `backend/Dockerfile`, `frontend/Dockerfile` | [deploy/README.md](deploy/README.md) |
| Code graph (graphify) | `graphify-out/GRAPH_REPORT.md` | [docs/architecture/code-graph.md](docs/architecture/code-graph.md) |
| Backend tests | `backend/tests/` | [backend/tests/README.md](backend/tests/README.md) |
| Buyer shared layer | `backend/buyer_foundation/` | [README](backend/buyer_foundation/README.md) |
| Frontend overview | `frontend/` | [frontend/README.md](frontend/README.md) |
| Console pages and API proxies | `frontend/app/console/`, `frontend/app/api/console/` | [frontend/app/console/README.md](frontend/app/console/README.md) |
| Components (marketing and console) | `frontend/components/` | [frontend/components/README.md](frontend/components/README.md) |
| Console server logic (auth, db, sendouts, pricing) | `frontend/lib/trade/` | [frontend/lib/trade/README.md](frontend/lib/trade/README.md) |
| Ops and deployment handoffs | `deliverables/deployment/*.md` | `DEPLOYMENT_HANDOFF.md` |
| Old guides and specs (historical) | `docs/guides/`, `docs/archive/` | read only when you need history |

### Agents (`backend/agents/<name>/`): each has a README.md and a context/ folder
| Agent | Route prefix | What it does | Console UI |
|---|---|---|---|
| [supplier_discovery](backend/agents/supplier_discovery/README.md) | `/api/v1/discovery` | Finds supplier leads on the web. **Also holds the shared DB connection and auth** | `SupplierDiscovery.tsx` |
| [supplier_qualification](backend/agents/supplier_qualification/README.md) | `/api/v1/qualification` | Checks suppliers with research and AI, plus market prices. **Holds the shared Gemini gateway** | `SupplierQualification.tsx` |
| [supplier_catalog_intake](backend/agents/supplier_catalog_intake/README.md) | `/api/v1/catalog` | Reads supplier catalog files into products | `SupplierCatalogIntake.tsx` |
| [supplier_stock_monitor](backend/agents/supplier_stock_monitor/README.md) | `/api/v1/stock*` | Asks suppliers for stock updates by email, reads their replies, and handles drafts and the email workspace | `SupplierStockMonitor.tsx`, `EmailDrafts.tsx` |
| [buyer_discovery](backend/agents/buyer_discovery/README.md) | `/api/v1/buyer-discovery` | Finds possible buyer companies | `BuyerDiscoveryManager.tsx` |
| [buyer_intent](backend/agents/buyer_intent/README.md) | `/api/v1/buyer-intent` | Spots buying signals and ranks opportunities | `BuyerIntentDashboard.tsx` |
| [buyer_rfq](backend/agents/buyer_rfq/README.md) | `/api/v1/buyer-rfq` | Takes in and reviews requests for quotes | `RFQReviewDashboard.tsx` |
| [buyer_matching](backend/agents/buyer_matching/README.md) | `/api/v1/buyer-matching` | Matches buyer needs to supplier stock | `BuyerMatchDashboard.tsx` |
| [export_quotes](backend/agents/export_quotes/README.md) | `/api/v1/export-quotes` | Handles export pricing, freight and sales records | `ExportQuotes.tsx` |
| [operations](backend/agents/operations/README.md) | `/api/v1/operations` | Holds pricing and compliance rules, the audit trail, the "is this allowed?" checks, and legacy admin | `OperationsDashboard.tsx` |

## Commands (PowerShell, from the repo root)
```powershell
# Setup
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements-dev.txt
cd frontend; npm ci

# Run
backend\.venv\Scripts\python backend\run.py      # API, 127.0.0.1:8000 (loads backend/.env)
cd frontend; npm run dev                          # http://localhost:3000
.\start-local.ps1                                 # both, with safety checks (needs an existing trade.db)
.\scripts\stop-local-backend.ps1                  # stop the backend on :8000 (-Frontend for :3000)

# Backend tests (run from backend/)
cd backend; .venv\Scripts\python -m pytest tests -q                       # all (~655 tests, ~8 min)
cd backend; .venv\Scripts\python -m pytest tests/test_buyer_rfq_intake.py -q   # one file
cd backend; .venv\Scripts\python -m pytest tests -q -k "matching"          # by name

# Frontend checks (run from frontend/)
npm run lint
npx tsc --noEmit          # typecheck (there is no npm script for it)
npm run build             # production build, with a source-fingerprint proof
```
Files named `tests/serve_*`, `tests/verify_*_live.py` and `tests/run_real_*` are **manual scripts, not unit tests**. The live ones call real providers, so run them only when asked.

## Hard rules
1. **Never delete, replace, reset or re-seed `frontend/data/trade.db`** or its backups. It holds real business data.
2. **Never send real email.** Keep `STOCK_EMAIL_MODE` set to mock, and never turn on the live-send switches unless the user explicitly asks.
3. Never print or commit secrets. `.env` files are private, and only `backend/.env.example` is shared.
4. **Before writing Next.js code**, read `frontend/AGENTS.md`. This Next version has breaking changes, so check `frontend/node_modules/next/dist/docs/`.
5. Tests must stay offline. `backend/tests/conftest.py` blocks live HTTP, so mock providers with `httpx.MockTransport`.
6. Agent output goes to a human for review before it changes business data. Keep that review step in place.
7. New backend code that several agents use goes in `backend/core/` (DB, secrets, service roles, migrations). Don't put it inside one agent. With no `CARDBOARD_*` env vars set, one process must still run everything exactly as before.
8. Commit or push only when the user asks.

## Working with subagents
- To **gather context**, launch the `explorer` subagent (`.claude/agents/explorer.md`: Sonnet, medium effort, read-only). Ask it for a short summary, not file dumps.
- To **carry out planned changes**, launch the `executor` subagent (`.claude/agents/executor.md`: Sonnet, medium effort).
- For work that touches several modules, launch one subagent per module in parallel. Each one reports back to the main session, and the main session merges the results.

## Documentation system (keep docs and code aligned)
| File | What goes in it |
|---|---|
| `<module>/README.md` | High-level overview of the module (template: `docs/templates/MODULE_README_TEMPLATE.md`) |
| `<module>/context/<topic>.md` | In-depth notes on one feature of the module (template: `docs/templates/CONTEXT_FILE_TEMPLATE.md`) |
| `docs/log/YYYY-MM-DD.md` | One log file per day: what we did, the files touched, problems hit, and next steps (template: `docs/log/_TEMPLATE.md`) |
| `docs/OPEN_QUESTIONS.md` | Questions we haven't decided yet: architecture choices, and anything we chose not to decide yet (`OQ-0xx`) |
| `docs/DECISIONS.md` | Decisions we took from the open questions, with the reasons (`D-0xx`) |

**Writing style for the log, open questions and decisions:** simple, plain English. Use short sentences and explain the "why". Avoid architecture jargon.

### At the end of EVERY task, before you say it is done
1. Update the `README.md` and `context/*.md` files of every module you changed: routes, tables, env vars, flows, tests, and the "Last verified" date.
2. If you added a new feature, add a new context file and link it from the module README.
3. If you added a new module, create its `README.md` and `context/` from the templates, and add a row to the Navigation tables in this file.
4. Add an entry for today to `docs/log/YYYY-MM-DD.md` (create the file if needed).
5. Add any new open questions to `docs/OPEN_QUESTIONS.md`. Move answered ones into `docs/DECISIONS.md` and mark them "Decided" in OPEN_QUESTIONS.md.
6. If commands, the stack or the top-level layout changed, update this file. **Keep this file under 200 lines** and put details in the module docs.

### At the start of a session
- Read this file, the last 2–3 files in `docs/log/`, and the open items in `docs/OPEN_QUESTIONS.md`.
- Before changing a module, read its README.md and the relevant context file.
