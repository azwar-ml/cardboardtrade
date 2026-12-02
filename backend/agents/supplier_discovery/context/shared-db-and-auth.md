# Supplier Discovery — Shared database and admin login

> Last verified against code: 2026-12-01

## Purpose
This module holds the database opener and the admin login check that most of the backend uses. If either changes, many agents are affected.

## How it works, step by step
1. `database_path()` finds `trade.db`: the folder is `TRADE_DATA_DIR` if set (a relative value is taken from `frontend/`), otherwise `frontend/data`. The file is `trade.db`. It is the same database the Next.js app uses.
2. `connection()` is a context manager: opens SQLite (20 second wait on locks), turns on foreign keys, returns rows by column name, commits on success, rolls back on error, always closes.
3. `migrate()` (called at startup in `main.py`) refuses to run if `trade.db` does not exist ("Initialize the existing frontend database... TRADE_DATA_DIR must match"). If discovery tables are missing, it first writes a `.pre-discovery-<time>.bak` backup. Then it runs `schema.sql`.
4. `now()` gives a UTC ISO time ending in `Z`. `database_fingerprint()` is a hash of the database path, used to confirm both services point at the same file.
5. `admin` (in `api.py`) reads the `cp_session` cookie, looks up an unexpired session for an active user, and returns the user. No cookie or an expired session gives 401; a role other than `admin` gives 403. For non-GET requests the `Origin` header, if present, must be this server or listed in `DISCOVERY_ADMIN_ORIGINS` (default localhost:3000 and 127.0.0.1:3000), else 403.

## Key code
| Where | What |
|---|---|
| `storage.py:database_path` | Where the database file is |
| `storage.py:connection` | Open, commit, rollback, close |
| `storage.py:migrate` | Backup then create tables |
| `storage.py:now`, `database_fingerprint`, `key`, `domain` | Small helpers |
| `api.py:admin` | Admin-only login check |

## Who imports it (from a code search of `backend/`)
Database helpers (`connection`, `now`, `database_path`, `domain`, `key`, etc.) from `agents.supplier_discovery.storage`:
- `main.py` (also `migrate`, `database_fingerprint`)
- `buyer_discovery/storage.py` (`database_path`), `buyer_discovery/providers.py` (`domain`, `now`)
- `buyer_intent/storage.py`, `buyer_matching/storage.py`
- `buyer_rfq/api.py`, `buyer_rfq/review.py`, `buyer_rfq/storage.py`
- `export_quotes/migration.py`
- `operations/api.py`, `operations/legacy.py`
- `supplier_catalog_intake/storage.py`
- `supplier_qualification/api.py`, `gemini.py`, `storage.py`, `verification.py`, `workflow.py`
- `supplier_stock_monitor/storage.py`
- `catalog_qa.py`, `stock_qa.py` (QA scripts)

The `admin` check from `agents.supplier_discovery.api`:
- `operations/api.py`, `operations/legacy.py`
- `supplier_catalog_intake/api.py`
- `supplier_qualification/api.py`
- `supplier_stock_monitor/api.py`, `drafts.py`, `email_workspace.py`, `workflow_console.py`

Other shared code (search, safe download, extraction) is imported by Buyer Discovery (`api`, `control`, `jobs`, `providers`, `scheduler`), Supplier Qualification (`research.py`) and Catalog Intake (`workflow.py`, `api.py`).

## Separate copies of login checks (not imported from here)
- `buyer_discovery/api.py:admin`: any signed-in role may do GET; only admin may do other methods.
- `buyer_rfq/api.py:admin`: own copy (not read in detail).
- `buyer_intent/api.py:user` and `admin`: `user` checks a read permission by role; `admin` needs role admin.

There is no `user` function in this module.

## Rules, guards and edge cases
- Use the SAME `TRADE_DATA_DIR` for the backend and frontend, and run one FastAPI worker (note at the top of `.env.example`).
- Startup stops if the database is missing.
- Session lookup uses the `sessions` and `users` tables owned by the frontend; this module does not create them.
- The different `admin` copies behave differently on GET requests. Be careful when changing roles.

## Tests
`backend/tests/conftest.py` and `test_discovery.py` set up test databases. Unclear whether the Origin check has its own test.

## Change notes
- 2026-11-25: First written from the code.

## Security notes (2026-12-01)
- Console sessions are looked up through `core/auth.py` (`session_user`). The database holds sha256(cookie), so old plaintext session rows no longer match and users sign in again. The role rule of this API is unchanged.
- Visitor address for supplier rate limits: see `core/auth.py:client_ip` and env `CARDBOARD_TRUST_CLIENT_IP_HEADER` in `backend/.env.example`.
