# Coordinated local restart (frontend + backend)

> Last verified: 2026-12-02. For the single Windows machine that runs the live app on `:3000` (Next.js) and `:8000` (FastAPI) against `frontend/data/trade.db`.

Restart both apps together. Sessions are stored hashed (since 2026-12-01), and the backend and the frontend must run the same code. A restart takes about two minutes. Signed-in users stay signed in, but any page left open needs a reload.

**Approval:** an operator restart needs the owner's go-ahead. A canonical migration (step 4) needs separate, explicit approval.

## Linux rollback release

The private Linux launcher is pinned through `~/.local/share/cardboardtrade/latest-quote-pilot` to `linux-quote-release.fy9eiLnb`. The frontend build ID is `607PHfXqci_GqlzsJaSR-`. Verify the complete package from the selected directory with `sha256sum --check --quiet SHA256SUMS` and use its paired frontend and backend. `previous-launcher-target` records the old pointer for traceability.

The December 4 rehearsal restarted the candidate, switched to `store-pilot-build.oQ4E3yQp` and the archived recovery release, reapplied the candidate, and restored a separate backup with its files. Workers were paused during the switch so pending inventory events remained available for replay. Quote pilot was disabled on both fallback builds. The normal workstation launcher enables the private quote pilot, so use the isolated recovery configuration below for rollback. See the [Linux release results](../docs/log/2026-12-04.md#quote-evidence-binding-and-linux-release).

Use the paired frontend and backend from commit `a3c4b04931df52da57ee97ae7abb61b8a1eb28bc` on `codex/rollback-safe`. The local installation is at `~/.local/share/cardboardtrade/releases/a3c4b04931df/`; its `REVISION` contains the full commit and `frontend/.next/BUILD_ID` is `e6oNOAK2aT2FXecrZ58N6`. The original `470a229` predates the cost-export restrictions and had a demo initializer on console login.

For a local rehearsal, use SQLite's backup API to copy the database into a new data directory and copy its associated files. Point both apps at the same absolute copy via `TRADE_DATA_DIR`. The tested fallback needs `discovery` in the API selector for supplier portal routes. The candidate uses `supplier_portal`. Keep `CARDBOARD_DISABLE_PROVIDERS=1`, `STOCK_EMAIL_MODE=mock`, `CARDBOARD_WORKERS=none`, `CARDBOARD_RUN_MIGRATIONS=0` and `CARDBOARD_RUN_RECOVERY=0` during the switch. Preserve the migrated role schema. Existing accounts sign in normally. An empty user table requires an explicit `CONSOLE_ADMIN_PASSWORD` to provision the first Super Admin at login.

Verify the installed frontend from its directory with `../bin/node scripts/console-build.mjs --check`. Start both services on loopback using that release's `../python/bin/python -m uvicorn main:app` from `backend/` and `../bin/node node_modules/next/dist/bin/next start` from `frontend/`, with the backend URL and ports set for the rehearsal. The package uses the local Python 3.12 environment at `~/.local/share/cardboardtrade/runtime-312`. See the [repaired rollback results](../docs/log/2026-12-03.md#repaired-rollback-release).

## 1. Before you stop anything

Run from the repo root, in PowerShell.

```powershell
cd backend; .venv\Scripts\python -m pytest tests -q -p no:cacheprovider; cd ..   # must be all passed
cd frontend; npx tsc --noEmit; npm run lint; node --test scripts/pricing-math.test.mjs; cd ..
```

Do not continue if anything fails.

## 2. Back up the live database (online, WAL-safe)

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
backend\.venv\Scripts\python -c "import sqlite3,sys; s=sqlite3.connect('file:frontend/data/trade.db?mode=ro',uri=True); d=sqlite3.connect(sys.argv[1]); s.backup(d); print(d.execute('PRAGMA integrity_check').fetchone()[0])" "frontend\data\trade.db.pre-restart-$stamp.bak"
```

The command must print `ok`. Keep the file. Never delete or overwrite earlier backups.

## 3. Stop the frontend, then the backend

The stop script checks that the listener really is this project's process before it stops anything.

```powershell
$web = (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 3000 -State Listen).OwningProcess
.\scripts\stop-local-backend.ps1 -ListenerId $web -Frontend
$api = (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8000 -State Listen).OwningProcess
.\scripts\stop-local-backend.ps1 -ListenerId $api
```

## 4. Only if approved: canonical migration

The supplier portal top-up adds one empty table, `supplier_review_assignments`. It was rehearsed on an isolated copy on 2026-12-02. The rehearsal checked the backup, row reconciliation, idempotency and two rollback paths, and every check passed.

```powershell
cd backend; .venv\Scripts\python -m agents.supplier_discovery.portal_migration --database ..\frontend\data\trade.db; cd ..
```

It prints the path of the verified backup it creates first. A second run prints `Supplier portal schema already present`.

## 5. Start both, with a fresh build

```powershell
.\start-local.ps1 -Rebuild
```

The script refuses to start if:
- the database is missing;
- a port is busy;
- the backend on `:8000` serves a different database or old code.

It always forces `STOCK_EMAIL_MODE=mock`.

## 6. Check

```powershell
Invoke-RestMethod http://127.0.0.1:8000/livez
Invoke-RestMethod http://127.0.0.1:8000/readyz
Invoke-WebRequest http://127.0.0.1:3000/console/login -UseBasicParsing | Select-Object StatusCode   # 200
```

Then sign in and open:
- Supplier Invitations, the Verification Center and Verified Virtual Inventory;
- Buyers;
- Admin → Pricing (it shows the read-only 7–12% gross margin policy);
- Export Quotations.

## 7. Reconcile the data

Compare table and row counts with the step 2 backup. Existing tables keep every row. Only new rows from normal use, plus the new empty table if step 4 ran, may differ.

```powershell
backend\.venv\Scripts\python scripts\reconcile-db.py "frontend\data\trade.db.pre-restart-$stamp.bak"
```

`lost rows` must be `{}`, and the exit code must be 0. The script is read-only and prints counts only. First used on 2026-12-02: 118 → 119 tables (`supplier_review_assignments` added, empty), 869 rows before and after, integrity ok.

## Rollback

- **Code problem:** stop both apps and switch to the designated, tested release pair for the host. The Linux pin and its service selectors are listed above. Keep the database and files together at their existing data path.
- **Migration problem:** stop writers, preserve the current data directory, and restore the verified pre-migration snapshot and its associated files to a separate directory. Boot both apps against the restore and reconcile it before an operator switches traffic. A code-only rollback uses the existing schema.
