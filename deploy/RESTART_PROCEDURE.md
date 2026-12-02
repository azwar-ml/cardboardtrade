# Coordinated local restart (frontend + backend)

> Last verified: 2026-12-02. For the single Windows machine that runs the live app on `:3000` (Next.js) and `:8000` (FastAPI) against `frontend/data/trade.db`.

Restart both apps together. Sessions are stored hashed (since 2026-12-01), and the backend and the frontend must run the same code. A restart takes about two minutes. Signed-in users stay signed in, but any page left open needs a reload.

**Approval:** an operator restart needs the owner's go-ahead. A canonical migration (step 4) needs separate, explicit approval.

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

- **Code problem:** stop both apps (step 3), restore the previous working tree, and run `start-local.ps1 -Rebuild`. The database stays as it is.
- **Migration problem:** stop both apps. Either drop only the new table:

  ```sql
  DROP TABLE supplier_review_assignments;
  ```

  This was proven identical to the original in the rehearsal. Or copy the migration's own `.bak` back over `trade.db` with the SQLite backup API, after first keeping a copy of the current file. Then start again.
