# Supplier Discovery

> Finds new Pakistani packaging suppliers on the web and saves them as unverified leads for an admin to review. It also holds the shared database and login code used by the whole backend.
> Last verified against code: 2026-12-03

## What it does
An admin starts a research job (or turns on a repeating schedule). The job searches the web through DuckDuckGo (using the SerpApi service), visits permitted supplier websites, reads company details from the pages, and saves each find as a "lead" with status "Pending Review". Nothing is trusted until a human reviews it. Leads are never invented: if a page has no proof, it is skipped.

This folder is also the "base" of the backend. Other agents import its database helper (`connection`, `now`, `database_path`) and its `admin` login check.

Supplier onboarding and purchasing are handled manually by Trade Ops for the initial operating phase. Discovery produces research leads for review. See [the export document checklist](../../../docs/guides/EXPORT_DOCUMENT_CHECKLIST.md) for the supplier file and shipment process.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes, the `admin` login check, schedule status for the screen |
| `storage.py` | Opens the shared SQLite database, creates tables, saves leads, finds duplicates |
| `schema.sql` | Table definitions (run by `migrate()` in `storage.py`) |
| `providers.py` | Talks to SerpApi, tracks the search budget and cache |
| `diagnostics.py` | Turns a finished job into a plain summary (counts, skip reasons) |
| `safety.py` | Safe page download: public sites only, robots.txt, size limit |
| `extraction.py` | Reads company name, city, email, phone and products from a page |
| `workflow.py` | The 6-step job (LangGraph), job start/cancel, and the scheduler loop |
| `scheduling.py` | Schedule settings, the 12-item city/product rotation |
| `control.py` | Lets an admin cancel a running job, even mid-download |

## API routes
Prefix: `/api/v1/discovery`. Guard: `admin` on every route (the whole router is protected).
| Method + path | Purpose |
|---|---|
| GET `/summary` | Totals, agent status, last job, schedule, search budget |
| GET `/public-evidence` | Latest 100 public-source evidence records |
| GET `/leads` | List leads (filters: q, city, product, status; paged) |
| GET `/leads/{id}` | One lead with sources, history, duplicates |
| POST `/leads/{id}/review` | Review, dismiss, mark duplicate, or reopen a lead |
| POST `/jobs/preview` | Show what a job would do and cost, without running it |
| POST `/jobs` | Start a job (returns 202) |
| GET `/jobs`, GET `/jobs/{id}` | List jobs; one job with attempts and diagnostics |
| POST `/jobs/{id}/cancel` | Cancel a queued or running job |
| POST `/provider/check` | Check the SerpApi account (free call) |
| POST `/schedule` | Save the repeating schedule |
| POST `/schedule/pause`, `/schedule/resume` | Turn the schedule off or on |

## Supplier portal ownership

Trade Ops mounts the onboarding, portal and supplier workspace routes under the `supplier_portal` service selector. Their implementation still lives beside Discovery and uses the existing shared database and helpers. The `discovery` selector serves the research routes.

## Background work
- `scheduler()` in `workflow.py` loops forever, waking every 5 seconds. Each wake it runs `scheduler_tick()`.
- `backend/main.py` (startup) first marks any Queued or Running job as Failed ("Service restarted"), then starts the scheduler as task `supplier-discovery-scheduler`, stored as `app.state.discovery_scheduler_task`.
- In recovery mode (`CARDBOARD_RECOVERY_MODE=1`) `main.py` skips starting workers and each tick does nothing.

## Data it owns
Tables in `schema.sql`: `discovery_leads`, `discovery_jobs`, `discovery_sources`, `discovery_attempts`, `discovery_activity`, `discovery_search_results`, `discovery_schedule`, `discovery_provider_check`.
It also keeps the search-budget record as one row in the shared `settings` table (key starts with `discovery.duckduckgo.`).
Reads from other modules: `users`, `sessions` (login), `vendors` and `enquiries` (duplicates and website "Selling request" submissions), and `ops_policy_versions` (via `agents.operations.api`, if present).

## Settings (env vars)
| Name | What it controls |
|---|---|
| `SERPAPI_API_KEY` | Key for web search. Can also be read from `backend/.env`. Never put it in the browser. |
| `DISCOVERY_SOURCE_POLICY` | `allowlist` (default) or `public` |
| `DISCOVERY_SEED_URLS`, `DISCOVERY_ALLOWED_DOMAINS` | Permitted sites (comma lists) |
| `DISCOVERY_MAX_PAGES` | Pages per job (default 12, max 20) |
| `DISCOVERY_MONTHLY_SEARCH_LIMIT`, `DISCOVERY_RESERVED_SEARCHES` | Local search budget (default 20 and 50) |
| `DISCOVERY_SEARCH_CACHE_SECONDS` | How long results are reused (default 6 hours) |
| `DISCOVERY_SCHEDULE_SECONDS`, `DISCOVERY_SCHEDULE_PRODUCT/CITY/KEYWORDS` | First-time schedule defaults |
| `DISCOVERY_ADMIN_ORIGINS` | Extra browser origins allowed for admin writes |
| `DISCOVERY_TEST_MODE` | Blocks live SerpApi calls in tests |
| `CARDBOARD_RECOVERY_MODE` | `1` turns off recurring work |
| `TRADE_DATA_DIR` | Folder holding `trade.db` (default `frontend/data`) |

## Connections
- **Uses:** SerpApi (web search), public supplier websites, `agents.operations.api.enforce_configuration` (policy check when enabling the schedule).
- **Used by:** almost every agent. See [context/shared-db-and-auth.md](context/shared-db-and-auth.md) for the full list. Buyer Discovery, Supplier Qualification and Catalog Intake also reuse the search, safe-download and extraction code.

## Console UI
`frontend/components/console/SupplierDiscovery.tsx`

## Tests
| Test file | What it checks |
|---|---|
| `test_discovery.py` | Jobs, leads, duplicates, search budget, safety |
| `test_scheduler_runtime.py` | Scheduler loop and runtime status |
| `test_supplier_ecosystem.py` | Supplier agents working together |
| `test_supplier_categories.py` | Product category matching |
| `test_automation.py` | Automation and rotation |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_discovery.py -q`
(What each file checks is inferred from its name; not every file was read.)

## In-depth context files
| File | Topic |
|---|---|
| [context/search-providers-quota.md](context/search-providers-quota.md) | SerpApi search, budget, cache |
| [context/page-safety-extraction.md](context/page-safety-extraction.md) | Safe downloads and reading pages |
| [context/job-graph.md](context/job-graph.md) | The 6-step job |
| [context/supplier-workspaces.md](context/supplier-workspaces.md) | Admin supplier pages: enquiries, invitations, verification, verified inventory, directory |
| [context/scheduling-pause-resume.md](context/scheduling-pause-resume.md) | Schedule, pause, resume, cancel |
| [context/lead-review.md](context/lead-review.md) | Lead statuses, review, duplicates |
| [context/shared-db-and-auth.md](context/shared-db-and-auth.md) | Shared database and admin login |

## Known gaps

Related open questions: OQ-001, OQ-002, OQ-010, OQ-017 (#10), OQ-022, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- `DISCOVERY_SEARCH_PROVIDER` appears in `.env.example` and in some test servers, but the code never reads it. Search is always DuckDuckGo via SerpApi.
- Only `admin` exists here; there is no `user` check in this module. Buyer Discovery, Buyer RFQ and Buyer Intent each have their own login check with slightly different rules (see the shared-db-and-auth context file).
- The backend Origin check on admin writes allows a request with no `Origin` header for server-to-server compatibility. Browser mutations through the Next.js console proxy require a same-origin `Origin` and reject a missing one before forwarding. Keep the backend private to the application host; direct backend route coverage and the internal-call trust boundary remain part of OQ-002.
- The "duplicate" review action does not merge data; it only marks the lead and links the target.
- `POST /provider/check` requires a request body (`Research`) that it does not use.

## Hardening notes (2026-11-29)
- Duplicate matching (`storage.matches`): an empty name key (for example a name written only in Urdu script) never matches anything. Leads are now found through the `name_key`, `domain` and email indexes instead of reading the whole table. Vendors are still compared in Python, because they have no key column.
- New indexes in `schema.sql`: lead email (lower and trimmed), `discovery_sources(lead_id)`, `discovery_attempts(job_id)`, `discovery_activity(lead_id)` and `(job_id)`.
- `portal.stage_monitor_update` keeps the supplier's `confirmed` date unless availability, quantity, units, price or currency really changed.
- `diagnostics.describe_job` skips activity rows whose detail is not valid JSON or has no url.
- Tests: `tests/test_hardening_batch_b.py`.

## Security notes (2026-12-01)
- Console sessions are looked up through `core/auth.py` (`session_user`). The database holds sha256(cookie), so old plaintext session rows no longer match and users sign in again. The role rule of this API is unchanged.
- Supplier sign-in and password-reset limits (`portal.py`) and the new per-visitor limit on `POST /supplier-onboarding/applications` (10 per hour per visitor, table `supplier_application_visitors`, created on first use) use `core.auth.client_ip`. That uses the `x-cardboard-client-ip` header only when `CARDBOARD_TRUST_CLIENT_IP_HEADER=1`; otherwise the caller address, as before. The per-email supplier login limit (8 per 15 minutes) was left as it is (owner decision).

## Supplier invitations and portal identity (2026-12-02)
- Who can be invited (D-007): `portal.invite_blockers()` decides this. Both invite endpoints use it, and so do the preview and the eligible list in `workspace.py`. The supplier must be approved by an admin (an approved application, or vendor status `active`). There must also be evidence it is in Pakistan: an approved application, a linked discovery lead, or a supplier country. A blank country is not evidence. Any non-Pakistan country blocks. "Onboarding already opened" no longer counts.
- Portal stock identity (D-006): `portal.eligible_stock` counts a supplier's portal stock only when an admin approved both the company review and the document review, the email is verified, the account is not suspended, and the facility address is in Pakistan. Email alone never counts. Product and stock approvals are separate. Known gap: `eligible_stock` does not itself check the `active` vendor status that D-006 mentions. `supplier_stock_monitor/domain.py` `eligibility` does. See the report for the open question.

Since 2026-12-06 the vendor invite endpoint supports `delivery: "manual"`. An assigned Supplier Manager or Super Admin can request a one-time password setup link from Manage supplier access. The link is returned when issued so the staff member can share it privately. SQLite stores only its hash, and the audit records the invitation ID. It uses the existing expiry and revocation rules and never calls the email provider. The supplier sets their own password, then signs in through the shared `/login` page.

## Supplier workspaces (2026-12-01)
The supplier admin pages are real workspaces now. New code is in `workspace.py` (invitations, verification queue, record detail, verified inventory, directory, profile) and `onboarding.py` (assignment, richer list and detail). New table `supplier_review_assignments` (run `portal_migration` once on each database). Invitation email in mock mode (`SUPPLIER_EMAIL_MODE` unset and `STOCK_EMAIL_MODE=mock`) writes a file to the Stock Monitor outbox and sends nothing. Details: [context/supplier-workspaces.md](context/supplier-workspaces.md). Tests: `tests/test_supplier_workspace_flow.py`.

## Supplier screening (2026-12-03)

The discovery workflow now uses company-specific packaging manufacture and Pakistan location evidence when screening candidates. Resellers and foreign factories serving Pakistan are excluded. Structured Pakistani addresses and common Urdu manufacturing cues are supported. A passing candidate goes to human review. See [lead quality](context/lead-quality.md).

## Lead quality fixes (2026-12-02)
Company names now come from schema.org, `og:site_name` or a cleaned title. Directory and listing pages are refused (page-level check, shared with buyer discovery). The city comes from the page. The search locale is a parameter (`region`, default `pk-en`). Details: [context/lead-quality.md](context/lead-quality.md). Known gap: `safety.py` still decodes pages as UTF-8.

## Structured fields and approval fill (2026-12-02)
Product records take optional size, unit, board build, flute, ply, GSM and category. Stock records take optional unit, weight and CBM per 1000. Verified inventory prefers these and falls back to reading old free text. Approving a company fills blank vendor city and address only. Details: `context/supplier-workspaces.md`. Test: `tests/test_supplier_structured_fields.py`.

## Supplier onboarding in Trade Ops

The `supplier_portal` service exposes applications, accounts, the manual document checklist, and Admin review. `portal_checklist.py` declares the required and optional PDFs and binds submission and approval to current revisions. `portal.py` applies that state to review, eligible inventory, and meeting scheduling. Suppliers see the meeting time and link in Communications. See the [supplier onboarding architecture](../../../docs/architecture/supplier-onboarding.md).

Supplier product and stock edits and catalog replacements use the existing revision records. The `buyer_listings.py` routes are served by `supplier_portal`. Historical listing records and staff-only listing rules are retained. Under D-028, the old public route returns 410 and buyer-facing stock browsing is retired. Staff select stock through internal verified inventory and matching.


## Private supplier onboarding (2026-12-06)

The public sales site removed its supplier application and sell enquiry. Staff onboard suppliers through Manage supplier access. Authorized staff can still record an application in the supplier onboarding API and review previous applications. Suppliers activate their accounts with a private invitation.

## Supplier verification by assignment (2026-12-07)

The Verification Center scopes Supplier Managers to their suppliers and individual records assigned to them by Super Admin. The API uses the same assignment checks for the queue, detail, history, related evidence, document downloads and decisions. A record assignment grants access to that record alone. Invitation issuance, supplier activation and stock publication still require the supplier account assignment. Super Admin has full access.
