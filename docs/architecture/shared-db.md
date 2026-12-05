# The shared database (`trade.db`)

> One SQLite file is used by both the Next.js console and the FastAPI backend. This page says where it lives, who writes to it, and who owns each table.
> Last verified against code: 2026-11-25

## The one rule
**Never replace, delete, recreate or reset `trade.db`.** It holds real business records. The code is built around this: every migration takes a backup first and checks the result. If you need a fresh database for a test or a demo, use a different folder (a disposable `.qa-...` folder, or a pytest `tmp_path`) and set `TRADE_DATA_DIR` to it. Do not open the live file with ad-hoc tools that write.

## Where it is
- Default: `frontend/data/trade.db` (with `-wal` and `-shm` side files while it is open).
- Override: the `TRADE_DATA_DIR` setting. A relative value is resolved against the `frontend/` folder. The backend and the frontend must see the same absolute folder. The `.env.example` file says to use the same absolute path in both services.
- Backend code: `database_path()` in `backend/agents/supplier_discovery/storage.py`.
- Frontend code: `DATA_DIR` in `frontend/lib/trade/db.ts`. That file also makes `frontend/data/files` and `frontend/data/outbox`.
- Every backend response carries an `X-Trade-Database` header (a hash of the database path). The legacy admin routes compare it with the console's value, so the two programs cannot quietly use different files.
- Backups sit next to the database, for example `trade.db.pre-discovery-<time>.bak`, `trade.db.pre-qualification.bak`, `trade.db.pre-migration-<time>.bak`, `trade.db.pre-export-<time>.bak`.

## Linux local baseline (2026-12-03)

The workspace uses the default data directory. The local baseline contains 120 application tables, seven system settings or schedule rows, and zero business records. The initial owner credential is configured in the private frontend environment file. The first console sign-in provisions the Super Admin. Keep QA users, sample policies and trade records on disposable copies. For backup and restore, include the SQLite snapshot, `files/`, `catalog-sources/` when present, and `outbox/`. The three-host deployment storage decision is [D-018](../DECISIONS.md#d-018--local-sqlite-and-deployed-postgresql-and-cloudinary).

## Who writes to it
- **Next.js (`better-sqlite3`, `frontend/lib/trade/db.ts`).** Opens the file in WAL mode with foreign keys on. It creates the original console tables itself. It signs users in (`users`, `sessions`, `login_attempts`). It also writes enquiries, uploads, items, sendouts and so on.
- **FastAPI backend (Python `sqlite3`).** Each agent opens its own short connections (`connection()` in `supplier_discovery/storage.py`, or a copy of it in a module's `storage.py`) with a 20 second timeout and foreign keys on. Workers and routes write many tables.
- The backend will not start if `trade.db` is missing. It expects the frontend to have made it.
- Run one backend process only. With WAL mode and write locks, two writers on the same tables are safe for SQLite, but the background loops assume a single process.

## How each module makes its tables
Three styles are used.
1. **`schema.sql` file.** A `CREATE TABLE IF NOT EXISTS` script, run by the module's `migrate()` at startup.
2. **Inline SQL in a Python file.** The schema text sits in `storage.py` or `drafts.py`, with `migrate()` running it. Some also add columns with `ALTER TABLE`.
3. **A separate migration script.** Run by a person, with a verified backup first. This includes the supplier portal, console roles and export quotes.

| Module | Style | Where |
|---|---|---|
| Console base tables (Next.js) | Inline SQL in TypeScript | `frontend/lib/trade/db.ts` |
| Supplier discovery | `schema.sql` | `backend/agents/supplier_discovery/schema.sql`. The frontend also applies it if `discovery_leads` is missing (after a `VACUUM INTO` backup) |
| Supplier portal and buyer listings | Migration script (not run at startup) | `backend/agents/supplier_discovery/portal_migration.py` applies `portal.sql` |
| Supplier qualification | Inline SQL, `ALTER TABLE` for later columns | `backend/agents/supplier_qualification/storage.py` |
| Supplier catalog intake | `schema.sql` | `backend/agents/supplier_catalog_intake/schema.sql` |
| Supplier stock monitor | `schema.sql`, plus `ALTER TABLE` | `backend/agents/supplier_stock_monitor/schema.sql` |
| Email drafts | Inline SQL | `backend/agents/supplier_stock_monitor/drafts.py` |
| Email workspace | Inline SQL | `backend/agents/supplier_stock_monitor/email_workspace.py` |
| Buyer foundation | `schema.sql` | `backend/buyer_foundation/schema.sql` |
| Buyer discovery | `schema.sql` | `backend/agents/buyer_discovery/schema.sql` |
| Buyer RFQ | `schema.sql` | `backend/agents/buyer_rfq/schema.sql` |
| Buyer intent | `schema.sql` | `backend/agents/buyer_intent/schema.sql` |
| Buyer matching | `schema.sql` | `backend/agents/buyer_matching/schema.sql` |
| Operations | `schema.sql` | `backend/agents/operations/schema.sql` |
| Export quotes | Migration script (not run at startup) | `backend/agents/export_quotes/migration.py` |

Startup order is listed in [backend/README.md](../../backend/README.md).

## Table owners
| Table or prefix | Owner |
|---|---|
| `users`, `sessions`, `login_attempts`, `settings` | Console base (`db.ts`). The backend reads `users` and `sessions` for sign-in. `settings` holds legacy pricing keys. |
| `enquiries` | Console base (`db.ts`). Also created by `migrate_sqlite.py`. Read by supplier discovery and buyer RFQ |
| `enquiry_request_limits` | Next.js SQLite bootstrap (`db.ts`). Current enquiry submission window counters. |
| `vendors`, `items`, `uploads` | Console base (`db.ts`). The supplier modules read and update them |
| `buyers`, `contacts`, `buyer_events` | Console base (`db.ts`). Legacy routes and buyer modules use them |
| `sendouts`, `sendout_messages` | Console base (`db.ts`) |
| `freight_lanes`, `origins` | Console base (`db.ts`). Edited through `operations/legacy.py` |
| `discovery_*` (leads, jobs, sources, attempts, activity, search_results, schedule, provider_check) | Supplier discovery. `discovery_activity` is also used by the legacy routes as an activity log |
| `supplier_profiles`, `supplier_portal_*`, `supplier_catalog_stock_links`, `supplier_buyer_listings` | Trade Ops supplier portal. The listing row records which approved stock revision the website can show. |
| `qualification_*` (jobs, evidence, prices, settings, ai_cache, ai_usage, ai_controls) | Supplier portal and buyer listings | Migration script (not run at startup) | `backend/agents/supplier_discovery/portal_migration.py` applies `portal.sql` |
| Supplier qualification |
| `catalog_*` (jobs, rows, products, audit, mappings, controls, ai_cache, ai_usage) | Supplier catalog intake |
| `stock_*` (settings, policies, contacts, watch, requests, messages, attachments, jobs, proposals, audit, delivery_events, events, ai_usage, ai_cache) | Supplier stock monitor |
| `email_drafts`, `email_draft_*`, `email_approvals`, `email_send_attempts`, `email_approval_audit` | Email drafts (stock monitor package) |
| `email_message_state`, `email_rfq_processing` | Email workspace (stock monitor package) |
| `buyer_workflow_events`, `buyer_workflow_runs`, `buyer_audit_log` | Buyer foundation |
| `buyer_discovery_*` (leads, jobs, sources, activity, schedule, job_reports, ai_runs) | Buyer discovery |
| `buyer_rfq*` (`buyer_rfqs`, events, extractions, workflow, revisions, clarifications, replies) | Buyer RFQ |
| `buyer_intent_*` (settings, source_versions, scan_cursor, jobs, assessments, reviews, changes, followups) | Buyer intent |
| `buyer_match_*` (settings, requirements, jobs, candidates, shortlists, decisions, invalidations, events, requirement_reviews) | Buyer matching |
| `ops_*` (policy_versions, evaluations, decisions, audit) | Operations |
| `export_records`, `export_audit` | Export quotes (via the migration script) |

I built this list by searching the code for `CREATE TABLE`. Tables made some other way, or by an older version of the code, may exist in the live file but are not listed (unclear). I did not open the live database.

## Tools around the database
- **`backend/migrate_sqlite.py`.** `python migrate_sqlite.py <path to trade.db>`. It takes a backup, adds `enquiries`, `login_attempts` and the supplier discovery schema, imports an old `requests.json` if one exists, then compares row counts, foreign keys and integrity. On any mismatch it restores the backup.
- **`scripts/verify-business-integrity.py`.** Reads `frontend/data/trade.db` in read-only mode and makes a signature (a hash per table) of all rows. Modes:
  - `<baseline.json> --backup <file>` takes a verified backup and writes a baseline.
  - `--compare` checks nothing has changed since the baseline.
  - `--compare-research-inserts`, `--compare-operations-migration` and `--compare-email-workspace-migration` (each with a backup path) check that only the expected new rows or tables were added. `--allow-new-sessions` allows new login sessions in the operations check.
- **`python -m core.role_migration --database <path>`** (from `backend`). Extends an older users table to accept Supplier Manager and Finance. It verifies a backup before replacing the users table, preserves row IDs and dependent references, and checks foreign keys before committing.
- **`backend/agents/export_quotes/migration.py`.** Makes a backup, checks it, then adds the two export tables in one transaction and checks foreign keys and integrity.
- **`backend/catalog_qa.py` and `stock_qa.py`.** Build fixtures only in a disposable folder named `.qa-...` or `.qa-stock-...`. They refuse any other folder.

## Known gaps
- Table names are only grouped by prefix. No single file lists every column.
- The base console tables are defined twice in practice: in `db.ts`, and (as a copy read out of `db.ts`) by `catalog_qa.py`, `stock_qa.py` and some `serve_*` scripts. A change to `db.ts` carries into them only because they read the same text.
- The export quotes migration is separate from startup, so a database can be missing those tables.
