# Run and test the private pilot on Linux

## This workstation

The installed launcher starts the verified pilot build and uses the existing `frontend/data/trade.db` for real pilot documents. Both services listen on loopback. The console uses the owner credentials already configured in `frontend/.env.local`. The first successful sign-in provisions one Super Admin when the database has no accounts.

```bash
pilot="$HOME/.local/share/cardboardtrade/bin/cardboardtrade-local"
"$pilot" start
"$pilot" status
"$pilot" test
"$pilot" stop
```

Open [console sign-in](http://127.0.0.1:3580/console/login) or the [local catalog](http://127.0.0.1:3580/catalog). Runtime logs are under `~/.local/share/cardboardtrade/local-runs`. The test command takes a read-only SQLite backup into a new private directory, runs backend tests inside a network namespace, then runs the frontend build and pricing tests. Test activity uses the copy.

The Store profile keeps research separate. The pilot uses mock email, disables providers, and runs only the catalog and matching workers. The 9% starting floor is configured in the private pilot environment file. Product overrides are set in **Console → Product margins** by Super Admin or Supplier Manager.

## Run source changes

Use Node 24 and Python 3.12, the versions used on this workstation. From the repository root, install the frontend lockfile and backend test dependencies.

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
(cd frontend && npm ci)
```

Stop the installed pilot before switching the same ports to a source build. Use a disposable database copy for development and tests. In Bash, export the following from the repository root and inherit these values in both service shells.

```bash
qa_data="$(mktemp -d)"
python3.12 - "$qa_data/trade.db" <<'PY'
import sqlite3
import sys
from pathlib import Path

source = Path("frontend/data/trade.db").resolve().as_uri() + "?mode=ro"
with sqlite3.connect(source, uri=True) as original, sqlite3.connect(sys.argv[1]) as copy:
    original.backup(copy)
PY
export TRADE_DATA_DIR="$qa_data" CARDBOARD_PROFILE=store
export CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock SUPPLIER_EMAIL_MODE=test
export CARDBOARD_QUOTE_PILOT=1 CARDBOARD_PILOT_MINIMUM_MARGIN=9
export CARDBOARD_WORKERS=catalog,buyer_matching CARDBOARD_RUN_MIGRATIONS=0 CARDBOARD_RUN_RECOVERY=0
export BACKEND_URL=http://127.0.0.1:8580 DISCOVERY_ADMIN_ORIGINS=http://127.0.0.1:3580
export SUPPLIER_PUBLIC_URL=http://127.0.0.1:3580
```

Run the following in separate terminals with those exports.

```bash
(cd backend && .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8580)
```

```bash
(cd frontend && npm run dev -- --hostname 127.0.0.1 --port 3580)
```

For a production-mode check, build with `npm run build` in `frontend/` and replace `npm run dev` with `npm run start`. For changes that require migrations, apply them to the copy before starting, using the commands in the [database guide](../architecture/shared-db.md).

## Pilot completion

Follow the [quote workflow](../../backend/agents/export_quotes/README.md#private-quote-pilot) to upload real buyer requirements and written supplier and freight quotes. After staff approve the shortlist and verify freight, Super Admin designates and internally approves one draft. Confirm who takes ownership of the order after approval before public activation.
