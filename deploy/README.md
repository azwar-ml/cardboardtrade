# Deploy

The release targets Python 3.12 and Node.js 24. Docker execution still requires
acceptance on the Linux target. See the [deployment handover](../deliverables/deployment/DEPLOYMENT_HANDOVER.md).

| File | What it is |
|---|---|
| `../backend/Dockerfile` | One backend image. Each container chooses its role with env vars. |
| `../frontend/Dockerfile` | Website and console. Build it from the repo root. |
| `compose.single-host.yml` | Stage 1: one machine, store processes with optional research sharing one data volume. |


**Local live restart:** see [RESTART_PROCEDURE.md](RESTART_PROCEDURE.md) for the coordinated frontend and backend restart, with backup, migration, checks and rollback.

For the installed private pilot on this Linux workspace, see [run and test the local pilot](../docs/guides/LOCAL_PILOT.md). Windows users can follow the [native PowerShell pilot setup](../docs/guides/WINDOWS_PILOT.md).

## Linux pilot launcher

`scripts/linux-pilot.sh` starts the sealed release selected by `latest-quote-pilot` under `~/.local/share/cardboardtrade/`. The workstation entry point `~/.local/share/cardboardtrade/bin/cardboardtrade-local` links to this script. It verifies the release manifest and frontend build before starting. `start` stops any recorded app pair and checks ports 3580 and 8580 before launching the selected pair. It tracks the launched PIDs with their process start times so a changed release pointer cannot hide a running process.

Use `stop` to stop both apps and verify the ports are free. A live PID left by the previous launcher format needs manual verification before the first upgrade. If the pilot cannot stop cleanly, keep the files and process records and fix forward. The private pilot binds to loopback with providers disabled and mock email.

For a disposable rehearsal, point `CARDBOARD_PILOT_BASE` at a separate launcher state and release tree, and set `CARDBOARD_PILOT_DATA` to the staging data directory. Use a separate checkout with staging-only frontend configuration. Run `scripts/tests/test-linux-pilot-stop.sh` for the isolated process-tracking regression.

## Roles in `compose.single-host.yml`

| Container | Runs | Key settings |
|---|---|---|
| `migrate` | Verify a backup if the DB exists, initialize and migrate, check integrity, then exit | `python -m core.initialize` |
| `api` | Store and trade routes, no background workers | `CARDBOARD_WORKERS=none`, `CARDBOARD_RUN_RECOVERY=0` |
| `research-worker` | Optional supplier and buyer research and qualification workers | `CARDBOARD_SERVICES=none` |
| `trade-worker` | Catalog, stock monitor and matching workers | `CARDBOARD_SERVICES=none` |
| `frontend` | Website and console on port 3000 | `BACKEND_URL=http://api:8000` |

What each setting means is in [backend/core/README.md](../backend/core/README.md).

The Compose API uses `CARDBOARD_PROFILE=store` and includes the supplier portal. Research workers require the separate Compose `research` profile. An operator running a separate research API can use `CARDBOARD_PROFILE=research CARDBOARD_WORKERS=none`. Keep that API private and configure its console routing separately. The profiles still share SQLite and local storage on one host.

## Before the first start

1. Put a copy of the real `trade.db` (or a backup) into the `trade-data` volume. Nothing in this setup creates or re-seeds it, and that is on purpose.
2. Check the copy for the supplier portal, console role and export quote schemas. Apply any missing [explicit migrations](../docs/architecture/shared-db.md#tools-around-the-database) against the copy before starting the API and workers. Each makes or requires a verified backup.
3. Set `TRADE_DEPLOYMENT_ID` to one random value, the same for every container. The frontend uses it to check that it is talking to the right backend.
4. Keep `STOCK_EMAIL_MODE=mock` unless the owner has explicitly approved live email.
5. Check health with `GET /readyz` on the API. It returns 503 if the DB doesn't answer or an enabled worker has stopped.

## Limits (read this before scaling)

- **One machine only.** All containers share one SQLite file. Don't put the volume on network storage, and don't run these containers on different machines. Several machines need PostgreSQL first (Stage 2 in [MICROSERVICES_READINESS.md](../docs/architecture/MICROSERVICES_READINESS.md)).
- **One copy of each worker container.** Job claims are now safe, but there are no job leases yet. Two copies of the same worker would each reset the other's running jobs on restart.
- The `api` container can have more than one copy behind a load balancer only after the frontend stops writing the DB directly (OQ-027) and sessions are checked through one place.
