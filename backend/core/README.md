# core: shared backend helpers

> Last verified against code: 2026-12-09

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
| `initialize.py` | Stopped-host release initializer. Verifies a backup of any existing database, applies console/schema and explicit role/portal/export migrations, and checks final integrity. |
| `console.sql` | Shared console base schema used by the release initializer, Next.js and backend QA fixtures. |
| `document_archive.py` | Optional operator command for authenticated Cloudinary archival and verified restore of explicitly selected accepted files. |

## Current console roles (partly verified 2026-12-09)

The stored staff role `admin` is displayed as **Super Admin**. The frontend capability map is in `frontend/lib/trade/roles.ts`; the backend's shared role sets are in `roles.py`. The following is the intended/current split. It is not a claim that every route and server action has been exhaustively tested.

| Role | Current access | Main limits / remaining work |
|---|---|---|
| Super Admin (`admin`) | Full console administration, staff accounts, supplier oversight, buyer work, pricing/quote approval, Finance records, exports and policy settings. | Production deployment and full route-by-route deny testing remain. |
| Supplier Manager | Assigned supplier onboarding, document/catalog/stock review and supplier portal management; buyer invitations, assigned buyer conversations/document review; product margin controls. | Cannot export supplier costs or use Finance records. Research/admin policy and final quote approval stay restricted. |
| Sales | Buyer enquiries and assigned buyer conversations, RFQ/research/matching and communication work. Technical inventory is visible where allowed. | Cannot review supplier or buyer documents, see supplier costs, or export inventory costs. |
| Finance | Supplier-cost views and inventory export; invoice and payment recordkeeping. | Cannot review suppliers, manage buyer conversations, or approve quotes. Accounting remains manual and incomplete. |
| Supplier account | Separate supplier session and portal for its own company, documents, catalog/product and stock submissions. | Cannot enter staff console; staff invitation and review are required. |
| Buyer account | Separate invited account for private RFQ, approved documents, staff messages and delivery tracking. | No public storefront or self-registration; staff creates access after enquiry. |

Shared sign-in page selects staff, supplier or buyer account type. The backend still uses separate session credentials and role rules for each account type; the role controls the destination and permissions.

**Verified:** A disposable browser run with providers disabled exercised supplier onboarding, invitation/login, catalog and stock revisions/review, buyer enquiry and invited login, document approval, tracking, Finance invoice/payment, and denied unauthorized Finance/supplier-cost actions. A focused backend run passed 165 RFQ, buyer portal, deal-thread and quote-export tests.

**Still unverified:** a generated inventory of every FastAPI method and Next server action against an approved permission matrix; denial checks for every role on every sensitive read/write; production Origin/CSRF behavior behind the deployment proxy; and the complete staff-role matrix outside the tested flows. Therefore RBAC is **partly implemented, not fully audited or release-certified**. Finance is an operational ledger, not a complete accounting system.

## More
- [context/service-roles.md](context/service-roles.md): how to split agents across processes.

## API service selection

The Trade Ops API uses the `supplier_portal` selector for both supplier onboarding and portal routers. It has no corresponding worker. The `discovery` selector serves supplier research routes. For a portal-only API process on the shared host, use `CARDBOARD_SERVICES=supplier_portal` and `CARDBOARD_WORKERS=none`.

## Tests
`backend/tests/test_core_services.py`, `backend/tests/test_security_hardening.py`.
