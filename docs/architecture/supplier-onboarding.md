# Supplier application intake

The public form at `/become-a-supplier` submits through a Next.js server action to FastAPI. The Admin-only workspace at `/console/supplier-enquiries` lists applications and records review outcomes, assignment, contact notes, and requests for changes.

The Trade Ops API mounts both supplier route groups with `CARDBOARD_SERVICES=supplier_portal` or the default `all`. Supplier Discovery has its own independent selector and worker.

## Storage and permissions

The additive startup migration creates `supplier_applications` and `supplier_application_events`. It takes and integrity-checks a SQLite online backup before adding the tables. Existing enquiry, vendor, catalog, and inventory records retain their existing schema and contents. Supplier application events retain the actor, time, action, and reason. Duplicate checks flag matching prior applications by normalized company, email, phone, domain, or registration number for Admin review.

FastAPI uses the existing console Admin session check for list, detail, and review. The public submission returns a reference and exposes no duplicate or review information.

## API and local operation

The API prefix is `/api/v1/supplier-onboarding`. Submit using `POST /applications`, list using `GET /applications`, open using `GET /applications/{id}`, and record an action using `POST /applications/{id}/review`.

Next.js uses `AGENTS_API_URL` or `BACKEND_URL` and defaults to the local FastAPI address. Both processes must use the same `TRADE_DATA_DIR`. Exercise startup and migrations in a disposable data directory with recovery mode enabled. Apply the usual authorization and backup review before any deployment against operational data.

The dashboard excludes the existing `demo-model` inventory marker from reported stock totals. Reported stock and verified stock are distinct. The existing catalog evidence path remains responsible for verified matching eligibility.

## Supplier Portal and Admin workspace

A portal account extends the existing vendor ID through `supplier_profiles`. Existing console users and supplier sessions use separate credential and session tables. The Admin linking endpoint accepts an existing vendor, a discovery lead, an application, or manual company details. It rejects conflicting source links and account email ownership. The public application form caps accepted submissions per email per hour.

Supplier pages are under `/supplier/`, including `login`, `register`, `forgot-password`, `reset-password`, `dashboard`, `profile`, `documents`, `products`, `catalogs`, `inventory`, `messages`, and `settings`. Admins use `/console/vendors/onboarding`, `/console/vendors/{id}/management`, `/console/supplier-invitations`, `/console/verification`, and `/console/verified-inventory`.

The FastAPI prefix is `/api/v1/supplier-portal`. Account endpoints include `POST /register`, `/login`, `/logout`, `/forgot-password`, and `/reset-password`, plus `GET /me`. Suppliers use `GET /records`, `GET /records/{id}/history`, `POST /records/{kind}`, `POST /files/{kind}`, and `GET /files/{revisionId}`. Admin endpoints include `POST /admin/link`, `GET /admin/vendors/{id}`, and per-vendor POST operations for invitations, revocation, suspension, review, messages, and queuing a catalog revision. The summary, invitation list, and verified stock endpoints are `GET /admin/summary`, `/admin/invitations`, and `/admin/inventory`.

The portal appends submissions, revisions, reviews, and audit events. Repeating an identical current submission reuses its revision. A material change creates a pending revision. Verified ready-stock results require independent company, product, and stock approvals, a confirmed active account, positive quantity, a recent confirmation, and a valid price. Calculated dimensional CBM uses the provided dimensions and quantity. The Admin catalog action places a supplier file in the existing catalog worker queue. Staff still review and publish extracted rows through the catalog agent.

## Manual document review and meeting

After activating an invitation, the supplier completes the Company profile and opens Business documents. The portal asks for PDF evidence of legal registration, tax registration, representative authority, a Pakistani manufacturing facility, two years of operations, and a bank account in the business name. Product specifications, applicable quality or compliance certificates, and the signed supplier agreement are optional for this review. An agreement can still be required before purchasing.

`POST /api/v1/supplier-portal/onboarding/submit` sends the current required revisions to the console Admin. The Admin opens the checklist in vendor management, reads and decides each required PDF in the Verification Center, and approves the current company profile last. The existing audit table records submission and approval against the exact company and required document revisions. Changes to required evidence suspend the approval until the supplier resubmits and the Admin reviews the current revisions. Existing portal accounts can continue their earlier review workflow until they submit the new checklist. The existing Admin credential authorizes review and scheduling. Supplier Managers can review onboarding documents and stock through the Verification Center. Super Admin assigns reviewers, manages invitations and shares meetings. The Manager response omits structured supplier costs and excludes raw catalog files.

After approval the Admin can share a future date and an external HTTPS meeting link via `POST /api/v1/supplier-portal/admin/vendors/{id}/onboarding/meeting`. The console accepts Pakistan time. Suppliers see the link and time in Communications and can reply in the portal. The console shows the registered email and company phone for direct contact. Posting a meeting creates a portal message and leaves email or phone contact to staff.

## Catalog, stock and buyer visibility

Suppliers manage CSV, XLSX or PDF catalogs on `/supplier/catalogs` (up to 2 MB per file). Replacing a catalog creates a revision under the same record. Prior files remain downloadable in history. The current file shows its Trade Ops import status. Trade Ops queues the current file in Catalog Intake, reviews its extracted rows, and selects which products to accept into internal inventory. Superseded files cannot be queued or published into internal inventory. Products already admitted through Catalog Intake retain their own review history and separate availability checks.

On `/supplier/products` and `/supplier/inventory`, suppliers can find records, edit the current version, inspect old versions, add stock for an existing product, and mark an unavailable lot out of stock. Revision checks stop an earlier edit form from overwriting a newer version. Quantity, pricing, sizes and confirmation dates remain subject to existing verification rules. A supplier stock or product revision can immediately make an approved lot ineligible while the current data awaits review.

In `/console/verified-inventory/{id}` the Admin sees the buyer publication state and can publish or hide each lot. The Admin chooses a generic buyer-facing name. The website displays that name and approved dimensions, ply and GSM when available. Each listing has a public reference that carries into its quote enquiry. The API sends an allowlisted projection without supplier identity, file or SKU, internal costs or exact stock count. Publication requires a current approved ready-stock lot and is attached to its current approval. Edits, withdrawal, expiry or suspension remove the lot from the public catalog when it ceases to qualify. A new stock approval needs a new selection for publication. Buyers use `/catalog` and the existing quote enquiry form. A publication is an invitation to enquire. Quote approval stays in the trade workflow.

The new `supplier_buyer_listings` table is installed by the existing `agents.supplier_discovery.portal_migration` command. Use an authorized database backup or disposable copy according to the setup below. The routes are mounted by the existing `supplier_portal` service selector. Suppliers and the public website do not need the Discovery service for these features.

## Isolated setup and email configuration

1. Initialize a disposable Next.js trade database in a new `TRADE_DATA_DIR`.
2. From `backend`, run `python -m agents.supplier_discovery.portal_migration --database <disposable-db-path>`. The command checks an online SQLite backup before adding the portal tables. FastAPI startup does not apply the portal migration.
3. Point both apps at the same isolated data directory. Use `SUPPLIER_EMAIL_MODE=test` and a matching `SUPPLIER_PUBLIC_URL` for local tests. Automated workflow tests capture activation links in a test provider. The test mode does not contact Resend.
4. For approved deployment, configure the HTTPS `SUPPLIER_PUBLIC_URL` and set `SUPPLIER_INVITE_DAYS` if the default seven days is unsuitable. Real invitations require `SUPPLIER_EMAIL_MODE=resend`, the existing Resend live authorization controls, recovery mode off, and per-send authorization. Public password-reset emails also require `SUPPLIER_RESET_EMAIL_AUTHORIZED=yes`. The existing signed Resend webhook tracks provider-reported delivery states.

## Remaining integration

An Admin can link an approved portal lot to a genuine published catalog product from the same vendor. Governed matching and pricing revalidate the linked revisions, stock dates, catalog provenance, qualification and Stock Monitor policy. A genuine supplier reply approved through Stock Monitor stages a new portal stock revision for review. Links currently allow one lot per catalog product. Unlinked catalog offers continue through the existing Stock Monitor evidence path. Legacy sendout matching excludes demo lots and requires an active supplier, future-dated or same-day price validity, current approved inbound stock evidence and fresh pricing.

Invitation history links to Email Operations, with deeper integration into its Outbox and inbound threading still pending. Portal file uploads reuse the existing ClamAV scanner. Install `clamscan` for production and use `SUPPLIER_REQUIRE_MALWARE_SCAN=true` to require it in staging. A public edge rate limit should complement the public application limit by email.

## Isolated browser acceptance

Build the frontend with `STOCK_QA_DIST_DIR=.next-stock-qa` and a disposable `TRADE_DATA_DIR`, then run `node scripts/supplier-portal-browser.mjs` from `frontend`. The script starts its own Next.js and Trade Ops processes with a fresh database, test invitation handling, and live providers disabled. It checks public application, invitation and login, required and optional labels, explicit submission, Admin approval, catalog upload, meeting visibility, verified inventory and stock revision invalidation. The backend supplier workflow test checks expired, revoked, and reused invitation tokens, password reset, cross-supplier authorization, catalog queue idempotency, and commercial eligibility.

The isolated run on November 28, 2026 passed 424 backend tests, TypeScript, ESLint, the frontend build-proof test, the production build, and the Chromium supplier workflow. Discovery-source linking, existing vendor reuse, and Stock Monitor reconfirmation staging passed in backend fixtures. The tests used disposable databases and test email. They did not exercise production Resend delivery or live supplier discovery.

## Admin workspaces (2026-12-01)
The enquiry, invitation, verification, verified inventory and directory pages are described in `backend/agents/supplier_discovery/context/supplier-workspaces.md`. Run `portal_migration` once more on each database to add `supplier_review_assignments`. With `SUPPLIER_EMAIL_MODE` unset and `STOCK_EMAIL_MODE=mock`, invitation emails go to the local mock outbox only.
## Manager-led supplier access

Open **Console → Verification Center → Manage supplier access**. Record the supplier's name, business email, Pakistani facility address and how it was verified. The workflow creates the supplier and assigns it to the staff member. The supplier sets up their account using the invitation and submits their checklist. Once the company and current required documents are approved, use **Activate verified supplier** on the company review page. After stock review, use **Buyer catalog** on the stock review page to publish or hide the approved lot. Super Admin can manage all suppliers. Managers can use the new controls only for suppliers assigned to them and receive no supplier unit cost in these views.
