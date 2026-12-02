# Supplier application intake

The public form at `/become-a-supplier` submits through a Next.js server action to FastAPI. The Admin-only workspace at `/console/supplier-enquiries` lists applications and records review outcomes, assignment, contact notes, and requests for changes.

## Storage and permissions

The additive startup migration creates `supplier_applications` and `supplier_application_events`. It takes and integrity-checks a SQLite online backup before adding the tables. Existing enquiry, vendor, catalog, and inventory records retain their existing schema and contents. Supplier application events retain the actor, time, action, and reason. Duplicate checks flag matching prior applications by normalized company, email, phone, domain, or registration number for Admin review.

FastAPI uses the existing console Admin session check for list, detail, and review. The public submission returns a reference and exposes no duplicate or review information.

## API and local operation

The API prefix is `/api/v1/supplier-onboarding`. Submit using `POST /applications`, list using `GET /applications`, open using `GET /applications/{id}`, and record an action using `POST /applications/{id}/review`.

Next.js uses `AGENTS_API_URL` or `BACKEND_URL` and defaults to the local FastAPI address. Both processes must use the same `TRADE_DATA_DIR`. Exercise startup and migrations in a disposable data directory with recovery mode enabled. Apply the usual authorization and backup review before any deployment against operational data.

The dashboard excludes the existing `demo-model` inventory marker from reported stock totals. Reported stock and verified stock are distinct. The existing catalog evidence path remains responsible for verified matching eligibility.

## Current limits

## Supplier Portal and Admin workspace

A portal account extends the existing vendor ID through `supplier_profiles`. Existing console users and supplier sessions use separate credential and session tables. The Admin linking endpoint accepts an existing vendor, a discovery lead, an application, or manual company details. It rejects conflicting source links and account email ownership. The public application form caps accepted submissions per email per hour.

Supplier pages are under `/supplier/`, including `login`, `register`, `forgot-password`, `reset-password`, `dashboard`, `profile`, `documents`, `products`, `catalogs`, `inventory`, `messages`, and `settings`. Admins use `/console/vendors/onboarding`, `/console/vendors/{id}/management`, `/console/supplier-invitations`, `/console/verification`, and `/console/verified-inventory`.

The FastAPI prefix is `/api/v1/supplier-portal`. Account endpoints include `POST /register`, `/login`, `/logout`, `/forgot-password`, and `/reset-password`, plus `GET /me`. Suppliers use `GET /records`, `GET /records/{id}/history`, `POST /records/{kind}`, `POST /files/{kind}`, and `GET /files/{revisionId}`. Admin endpoints include `POST /admin/link`, `GET /admin/vendors/{id}`, and per-vendor POST operations for invitations, revocation, suspension, review, messages, and queuing a catalog revision. The summary, invitation list, and verified stock endpoints are `GET /admin/summary`, `/admin/invitations`, and `/admin/inventory`.

The portal appends submissions, revisions, reviews, and audit events. Repeating an identical current submission reuses its revision. A material change creates a pending revision. Verified ready-stock results require independent company, product, and stock approvals, a confirmed active account, positive quantity, a recent confirmation, and a valid price. Calculated dimensional CBM uses the provided dimensions and quantity. The Admin catalog action places a supplier file in the existing catalog worker queue. Staff still review and publish extracted rows through the catalog agent.

## Isolated setup and email configuration

1. Initialize a disposable Next.js trade database in a new `TRADE_DATA_DIR`.
2. From `backend`, run `python -m agents.supplier_discovery.portal_migration --database <disposable-db-path>`. The command checks an online SQLite backup before adding the portal tables. FastAPI startup does not apply the portal migration.
3. Point both apps at the same isolated data directory. Use `SUPPLIER_EMAIL_MODE=test` and a matching `SUPPLIER_PUBLIC_URL` for local tests. Automated workflow tests capture activation links in a test provider. The test mode does not contact Resend.
4. For approved deployment, configure the HTTPS `SUPPLIER_PUBLIC_URL` and set `SUPPLIER_INVITE_DAYS` if the default seven days is unsuitable. Real invitations require `SUPPLIER_EMAIL_MODE=resend`, the existing Resend live authorization controls, recovery mode off, and per-send authorization. Public password-reset emails also require `SUPPLIER_RESET_EMAIL_AUTHORIZED=yes`. The existing signed Resend webhook tracks provider-reported delivery states.

## Remaining integration

An Admin can link an approved portal lot to a genuine published catalog product from the same vendor. Governed matching and pricing revalidate the linked revisions, stock dates, catalog provenance, qualification and Stock Monitor policy. A genuine supplier reply approved through Stock Monitor stages a new portal stock revision for review. Links currently allow one lot per catalog product. Unlinked catalog offers continue through the existing Stock Monitor evidence path. Legacy sendout matching excludes demo lots and requires an active supplier, future-dated or same-day price validity, current approved inbound stock evidence and fresh pricing.

Invitation history links to Email Operations, with deeper integration into its Outbox and inbound threading still pending. Portal file uploads reuse the existing ClamAV scanner. Install `clamscan` for production and use `SUPPLIER_REQUIRE_MALWARE_SCAN=true` to require it in staging. A public edge rate limit should complement the public application limit by email.

## Isolated browser acceptance

Build the frontend with `STOCK_QA_DIST_DIR=.next-stock-qa` and a disposable `TRADE_DATA_DIR`, then run `node scripts/supplier-portal-browser.mjs` from `frontend`. The script starts its own local processes with a fresh database, a test email provider, and recovery mode. It checks public application, Admin onboarding, invitation acceptance, login, document and product submission, independent approvals, verified inventory, and stock revision invalidation. The backend supplier workflow test checks expired, revoked, and reused invitation tokens, password reset, cross-supplier authorization, catalog queue idempotency, and commercial eligibility.

The isolated run on November 28, 2026 passed 424 backend tests, TypeScript, ESLint, the frontend build-proof test, the production build, and the Chromium supplier workflow. Discovery-source linking, existing vendor reuse, and Stock Monitor reconfirmation staging passed in backend fixtures. The tests used disposable databases and test email. They did not exercise production Resend delivery or live supplier discovery.

## Admin workspaces (2026-12-01)
The enquiry, invitation, verification, verified inventory and directory pages are described in `backend/agents/supplier_discovery/context/supplier-workspaces.md`. Run `portal_migration` once more on each database to add `supplier_review_assignments`. With `SUPPLIER_EMAIL_MODE` unset and `STOCK_EMAIL_MODE=mock`, invitation emails go to the local mock outbox only.
