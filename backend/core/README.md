# core: shared backend helpers

> Last verified against code: 2026-12-02

## What it is
Small shared pieces that more than one agent needs, so they do not live inside one agent.

## Files
| File | What |
|---|---|
| `db.py` | `now`, `database_path`, `database_fingerprint`, `connection` for the one SQLite file. The old import path `agents.supplier_discovery.storage` still re-exports them. |
| `settings.py` | `secret(name)`: a name present in the process environment wins, even when blank. Otherwise it reads `backend/.env`. `CARDBOARD_DISABLE_PROVIDERS=1` blanks every `*API_KEY*` name. Use it for QA and offline runs (added 2026-12-01 after QA found that blank env vars fell back to the real keys). |
| `auth.py` | `session_user(conn, cookie, fields)` finds the signed-in console user by comparing sha256(cookie) to `sessions.token`. `client_ip(request)` gives the visitor address for rate limits (uses `x-cardboard-client-ip` only when `CARDBOARD_TRUST_CLIENT_IP_HEADER=1`). Each API keeps its own role rule. |
| `services.py` | Reads `CARDBOARD_SERVICES`, `CARDBOARD_WORKERS`, flags and CORS origins. |
| `profit_policy.py` | Fixed owner pricing policy (D-009): gross margin, band 7-12%. `read(conn)` returns it and reports `settings_conflict` if the old `profit_*` rows in `settings` disagree (those rows are ignored). `effective_minimum(x)` lets an Operations minimum raise the floor inside 7-12, and returns a warning if it is outside. Used by export quotes and Operations. |
| `migrate.py` | `run_migrations()` and the `python -m core.migrate` command. |

## More
- [context/service-roles.md](context/service-roles.md): how to split agents across processes.

## API service selection

The Trade Ops API uses the `supplier_portal` selector for both supplier onboarding and portal routers. It has no corresponding worker. The `discovery` selector serves supplier research routes. For a portal-only API process on the shared host, use `CARDBOARD_SERVICES=supplier_portal` and `CARDBOARD_WORKERS=none`.

## Tests
`backend/tests/test_core_services.py`, `backend/tests/test_security_hardening.py`.
