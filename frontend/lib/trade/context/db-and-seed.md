# Database and first-run seed

> Last verified against code: 2026-11-29

## Purpose
`db.ts` opens the shared SQLite file and makes sure the console tables exist. `seed.ts` fills a new database with demo users, vendors, buyers and stock so the console is not empty.

## How it works, step by step
1. `db.ts` works out `DATA_DIR`. It is `TRADE_DATA_DIR` if set, else `data`, resolved from the `frontend/` folder. It creates `data/`, `data/files/` and `data/outbox/`.
2. `db()` opens `trade.db` once per process (kept on `globalThis`). It turns on WAL mode and foreign keys. After the schema it adds `login_attempts.updated_at` if it is missing.
3. If the table `discovery_leads` is missing, it first makes a backup copy named `trade.db.pre-discovery-<time>.bak` (`VACUUM INTO`). Then it runs the `SCHEMA` text from `db.ts`. Then, only in that case, it runs `backend/agents/supplier_discovery/schema.sql`.
4. `getSetting` and `setSetting` read and write the `settings` table.
5. `ensureSeeded()` (in `seed.ts`) returns at once if setting `seeded` is `2`. Otherwise it runs `seed()` once.
6. Step one of `seed()` (when `seeded` is not `1`): in one transaction it inserts three users, the pricing settings, freight lanes, origins, vendors from the JSON files, demo buyers with contacts and history. Then it sets `seeded = 1`. In production with no `CONSOLE_ADMIN_PASSWORD` it throws an error. In production with no `CONSOLE_SALES_PASSWORD` it creates only the admin (no `sales123` default), logs a warning, and leaves vendor and buyer account managers empty.
7. Step two: for each vendor that sells boxes, it builds a demo Excel list, stores it, runs the normal upload check, and publishes it as demo stock. Then it sets `seeded = 2`.

## Key code
| Where | What |
|---|---|
| `db.ts:db` | Open database, run schema |
| `db.ts:SCHEMA` | Tables for users, sessions, login_attempts, settings, enquiries, freight_lanes, origins, vendors, uploads, items, buyers, contacts, buyer_events, sendouts, sendout_messages |
| `db.ts:json` | Safe JSON parse with a fallback |
| `seed.ts:ensureSeeded`, `seed` | First-run fill |
| `seed/buyers.ts` | Demo buyers (fictional, `example.com` emails) |
| `seed/inventory.ts` | Demo stock rows |
| `seed/vendors-known.json`, `vendors-gap.json` | Vendor research data |

## Data it reads and writes
Writes all the tables listed above. Tables made by the backend (for example agent and stock tables) are not made here, except the supplier discovery schema in step 3. Code here checks `sqlite_master` before reading some of them (for example `catalog_products`, the `stock_inventory_freshness` view).

## Rules, guards and edge cases
- Seed users: one admin and two sales users, with emails at `cardboardpackage.com`. Passwords come from `CONSOLE_ADMIN_PASSWORD` and `CONSOLE_SALES_PASSWORD`. If those are not set (outside production) weak demo defaults are used. The values are in `seed.ts`; they are not copied here.
- Both sales users share one password variable.
- Demo buyers are marked `is_demo = 1`.
- Data in `data/` is business data and gitignored.
- The backend also opens this same file. Who changes the schema first is unclear.

## Tests
No unit tests found. `scripts/prepare-disposable-qa.mjs` appears to prepare QA copies of the database; it was not read in detail.

## Change notes
- 2026-11-25: First write-up.
