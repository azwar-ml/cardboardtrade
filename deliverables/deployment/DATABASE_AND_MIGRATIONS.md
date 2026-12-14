# Database and migrations

Canonical development storage is `frontend/data/trade.db`. On deployment
point both services at the same absolute `TRADE_DATA_DIR`. Use the explicit
release command with both services and workers stopped.

```sh
cd backend
TRADE_DATA_DIR=/srv/cardboard/data .venv/bin/python -m core.initialize
```

The initializer verifies an online SQLite backup for existing storage, installs
the shared console schema, applies the staff role migration and backend
migrations, runs the explicit supplier portal and export migrations, and
checks integrity and foreign keys. If a step fails, the startup dependency
keeps Compose services down. Inspect and retry against the backup copy first.
Each rerun against an existing file makes a new backup. Set retention on verified
copies. Fresh initialization produced 141 tables. Running twice against an
upgrade copy preserved the original 141 tables and created one additive table.
The canonical database comparison found all original rows unchanged.

Use WAL on supported local disk. Keep one authoritative database and matching
private files. Stop all writers before deployment changes, cleanup or restore.
