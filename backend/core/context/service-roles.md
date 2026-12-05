# core: service roles (running a subset of agents)

> Last verified against code: 2026-12-03

## Purpose
Let one process run only some agents, without moving off SQLite. With no env vars set, the process runs everything, as before.

## How it works
1. `main.py` reads `CARDBOARD_SERVICES` and mounts only those routers. Empty or `all` means every router. `none` means no agent routers, for a worker-only process (health routes stay).
2. On start-up, if `CARDBOARD_RUN_MIGRATIONS` is not 0, it runs `core.migrate.run_migrations()`. The discovery migration runs first because it gives a clear error when `trade.db` is missing. The supplier onboarding migration runs right after it (it used to run first and crashed with FileNotFoundError on a missing file).
3. Unless `CARDBOARD_RECOVERY_MODE=1`, it walks the worker registry. For each worker named in `CARDBOARD_WORKERS`, it runs that worker's recovery (unless `CARDBOARD_RUN_RECOVERY=0`) and then starts the task. Buyer RFQ recovery follows the `buyer_rfq` service. In `CARDBOARD_WORKERS`, empty or `all` means every worker and `none` means no workers, for an API-only process. `none` cannot be combined with other names.
4. On shutdown it cancels every task and waits with `gather(return_exceptions=True)`, so a worker that already crashed cannot block the others.

## Store and research profiles

Set `CARDBOARD_PROFILE=store` for the storefront and manual trade flow. It excludes supplier and buyer discovery, supplier qualification and buyer intent from both the API and worker list. Set `CARDBOARD_PROFILE=research` for a separate operator-only process. Its service and worker lists contain only those four research modules. API and worker allowlists can narrow a profile further. An explicit name outside the selected profile stops startup. An unset profile or `all` keeps the existing combined mode. Keep providers disabled in staging.

## Supplier portal on Trade Ops

The `supplier_portal` selector mounts both `/api/v1/supplier-onboarding` and `/api/v1/supplier-portal`, including the supplier admin workspace. The `discovery` selector mounts supplier research. Default or `all` mounts both. Because worker selection is independent, a portal-only process can use `CARDBOARD_SERVICES=supplier_portal` with `CARDBOARD_WORKERS=none`. This switch does not change migration ownership or shared SQLite storage.

## Health
- `/livez`: always 200.
- `/readyz`: runs `SELECT 1` and checks each enabled worker task is not done. 503 if anything fails.
- `/health`: unchanged.

## Rules and cautions
- All processes still share one SQLite file, so run migrations and recovery in only one process. Recovery marks "Running" jobs as failed, so a second process must set `CARDBOARD_RUN_RECOVERY=0`.
- Unknown names in the switches stop start-up with a clear error.
- Job claims now use `UPDATE ... WHERE status='Queued'` and skip if no row changed, so two workers cannot take the same job (matching, intent, qualification, discovery; catalog already did).
- The stock worker loop logs and retries after an error, for example "database is locked".
- `TRADE_DEPLOYMENT_ID`: when set, the `X-Trade-Database` header is sha256 of that text (utf-8). Otherwise it is the path hash as before.

## Tests
`backend/tests/test_core_services.py`.
