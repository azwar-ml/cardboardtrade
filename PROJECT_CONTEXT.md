# Cardboard Package / Cardboard Trade — Project Context

Shared, curated project knowledge for Codex, Claude, Antigravity, and human contributors. Updated 2026-12-14 (decisions through D-040) from the local working tree. This file is not a chat transcript and does not sync conversations between tools. Read the [as-built design](docs/architecture/AS_BUILT_SYSTEM_DESIGN.md) for implemented architecture, the [three-server growth plan](docs/architecture/THREE_SERVER_GROWTH_PLAN.md) for the proposed architecture, and module READMEs for details. Code and current runtime evidence take precedence over documentation. Older observations below are dated; do not treat prior test results as a current production check.

## Single-host release remediation (2026-12-14)

The deployment phase uses one authoritative SQLite database on local storage.
Future scraper and agent hosts must use authenticated interfaces to the owner
host. No external database is required or introduced in this phase.

`python -m core.initialize` is the stopped-host deployment entry point. It
shares the console schema with Next.js, verifies an existing backup and applies
the portal, export and role migrations. Fresh and upgrade copies passed repeated
initialization. All 141 canonical table contents remained unchanged.

The Python 3.12 release lock scanned with zero reported advisories. The clean
Node 24 lock reduced npm's 16 reported entries to five moderate entries in one
glob dependency chain. The original 781 backend tests and two new archive tests
passed, as did the 16-case browser regression, lint, production build and nine
Node tests. Target Linux container execution remains unverified.

Live free tests established a private Cloudinary archive/upload/restore cycle
with four synthetic fixtures and two bounded discovery searches with no
accepted leads. Gemini authenticated and counted synthetic input tokens for
two enabled workloads. Free generation and actual Resend delivery remain
unverified. Resend domain metadata authenticated. Public production and
distributed deployment remain **NO-GO**. Private single-host staging is
**CONDITIONAL GO** with the gates in the
[release handover](deliverables/deployment/DEPLOYMENT_HANDOVER.md).

## Pre-deployment audit (verified locally 2026-12-14)

At `6c196d1` on Windows/Python 3.12.6/Node 24.13.0, the provider-disabled audit
completed 781 unique backend tests with passing latest results, combining three
complete batches and targeted retests. Three QA fixture defect groups were fixed;
production provider controls and business policy were unchanged. Lint, TypeScript,
isolated production build, eight Node tests, the existing public enquiry and
supplier/buyer/Finance/shipment browser workflows, and 67 page/access checks passed.
The older general browser regression still has 10 failures out of 16 assertions;
it contains obsolete demo expectations and selectors and is not a clean gate.

The consistent SQLite backup was healthy, and the final logical comparison found
all 141 canonical tables unchanged. Fresh QA bootstrap needs the explicit supplier
portal and export migrations in addition to ordinary startup migrations. The 168
pending review units reconcile to saved queues; the saved 12.1% Operations minimum
and quarantined incoming message were preserved. No live provider, delivery,
payment or real commercial completion is certified. PostgreSQL/shared object
storage and multi-host job coordination remain proposed.

The local dependency scan reports 16 advisories across six installed Python
packages; applicability needs review. npm audit reports none. Docker is unavailable
here, and the backend image still names Python 3.9. Private single-host native QA
staging is **CONDITIONAL GO** with isolated data, providers off and mock email;
production and three-server deployment are **NO-GO**. See the local
[master report](docs/qa/pre-deployment/MASTER_QA_REPORT.md) and
[handover](docs/qa/pre-deployment/SHEHRYAR_HANDOVER.md).

Documentation availability: several architecture/acceptance/decision files linked
below are absent from this checkout, and `/docs/` is ignored. Historical copies
were read from Git at `897c08fcd9cd` as dated context, not current acceptance.
Preserve the local QA pack separately; no new business or architecture decision
was made by this audit.

## Current decisions and status (2026-11-29)

| Topic | Status | Shared understanding |
|---|---|---|
| Deployment | **Implemented:** Next.js + FastAPI share a local SQLite file. Per-process roles (`CARDBOARD_SERVICES`, `CARDBOARD_WORKERS`, `CARDBOARD_RUN_MIGRATIONS`, `CARDBOARD_RUN_RECOVERY`), guarded job claims, `/livez` and `/readyz`, and `TRADE_DEPLOYMENT_ID` exist since 2026-11-29. With no vars set, one process runs everything as before. Container files in `deploy/` have **not been run** with Docker. **Proposed:** three deployment roles | Today's code can run several processes on **one** machine. A second machine needs PostgreSQL (the decided target, D-011: finish the product locally first, then host on the three-server plan), job leases, shared file storage, and the frontend's direct DB writes moved behind APIs. See [microservices readiness](docs/architecture/MICROSERVICES_READINESS.md) (stages and issue register) and the [2026-12-01 acceptance report](docs/architecture/ACCEPTANCE_REPORT_2026-12-01.md) (what was exercised, benchmarks, owner decisions). `CARDBOARD_DISABLE_PROVIDERS=1` switches off every provider key for QA. Console sessions are stored hashed since 2026-12-01, so restart the frontend and backend together and the [growth plan](docs/architecture/THREE_SERVER_GROWTH_PLAN.md). Rust, distributed deployment, and WhatsApp are not implemented. |
| Market eligibility | **Decided 2026-12-02 (D-008), expanded 2026-12-08 (D-038)** | We source only from verified Pakistani suppliers. Target buyers are bulk commercial purchasers in the six Gulf (GCC) countries, the USA, UK and EU-27. Pakistan and other out-of-scope countries remain excluded; unknown countries are never eligible. Backend/frontend geography gates accept GB/UK. UK-specific research sources and authorization remain pending. Existing saved buyer schedules may need a versioned scope migration. See the [discovery gap review](docs/architecture/DISCOVERY_CODE_GAP_REVIEW.md). |
| Automated discovery | **Partly implemented, not proven live** | Python buyer and supplier search/crawl workflows exist. Buyer live and recurring runs have separate gates; local saved schedules were disabled when inspected. The supplier workflow uses bounded searches. Maps, social, and directory bulk connectors are not implemented. Provider activation and live yield require separate verification. |
| Scrape history | **Partial** | Discovery jobs, candidate/lead evidence, and some cache or cooldown state are persisted. There is no complete, versioned archive of every fetched page and crawl decision. The proposed Rust service adds source snapshots, hashes, skip reasons, and retention rules. |
| Demo and fallback | **Implemented, must be labeled** | Normal startup provisions only a configured first Super Admin. Synthetic buyers and stock are reserved for isolated QA, and the agent registry contains static metadata without sample metrics. Deterministic extraction can replace optional AI; mock email produces local artifacts, not delivered messages. Do not count any of these as verified live leads, stock, or outreach. |
| Human review | **Accepted business rule** | Discovery, evidence gathering, scoring, deduplication, and refresh may run automatically. A person reviews a lead before first outreach. Payments, bank changes, contracts, binding orders, fraud/compliance exceptions, and material commercial exceptions require human approval. |

**Status discipline:** `implemented` means a code path exists; it does not imply configured providers, a running scheduler, or production acceptance. `Proposed` means design only. Record the observation date, source path, and verification method for any new claim about live operation. Never copy an unverified assistant statement into this file as fact.

## Local rehearsal and deployment storage (2026-12-03)

The Linux workspace now has a clean local SQLite baseline at `frontend/data/trade.db`. Rehearsals use backups of that file. For the three-server deployment, D-018 selects PostgreSQL on one application host and Cloudinary for document files. The application currently stores files locally. Database host placement and network latency measurements are pending.

The Linux rollback build is pinned to `a3c4b04931df` on `codex/rollback-safe`. It uses the archived service layout and the current clean-login and cost-export rules. See the [rollback runbook](deploy/RESTART_PROCEDURE.md#linux-rollback-release).

## Enquiry-first release (current buyer flow; decision history from 2026-12-04 onward)

The public website collects buyer enquiries and offers a guest 3D box request; it does not provide a buyer storefront, public catalog or cart. Staff review requests and invite buyers to the private portal for follow-up, documents and delivery tracking (D-028 through D-039). Supplier portal and staff-led catalogue-to-quote work remain available. Supplier discovery, buyer discovery, supplier qualification and buyer intent have a separate opt-in profile (D-019). Public launch remains on hold.

The enquiry route now checks shared and trusted-visitor quotas before reading the form, bounds request size, validates every attachment before writing files, and cleans up files on a failed save. The code was exercised on disposable SQLite. Public launch remains on hold. See [D-026](docs/DECISIONS.md#d-026--bound-public-enquiry-intake-on-the-same-host).

## Supervised quote pilot (2026-12-04)

D-020 allows one internally approved export draft in private pilot mode. The configured 9% starting floor can be overridden per catalog product by Supplier Manager or Super Admin. Pilot approval reads the current floors and both written originals. Freight must match the reviewed delivery point and country. Super Admin can replace a rejected draft before any pilot quote has been approved (D-021). See the [quote evidence and pilot workflow](backend/agents/export_quotes/README.md#private-quote-pilot).

D-022 extends the quote guard to the door-to-door Incoterm named place, each selected product, and each allocation's verified supplier price per piece in its original currency. Staff reconfirm changed prices in inventory and approve a fresh shortlist before creating an updated draft.

The Linux launcher selects the sealed build that passed the D-022 staging flow and rollback. Real pilot documents and activation remain pending. See the [Linux release results](docs/log/2026-12-04.md#quote-evidence-binding-and-linux-release).

The latest provider-disabled rehearsal on a SQLite copy passed supplier upload through quote replacement and approval, including rejection for the wrong city and country. Real pilot documents and live activation remain pending. Verified inventory now reads stock and publication evidence in batches while retaining the same offer and version semantics. See the [staging evidence and inventory measurements](docs/log/2026-12-04.md#store-stabilization-and-quote-rehearsal).

The next candidate is `b8948ec`. A December 5 read-only preflight found that the canonical database lacks the buyer portal tables, and the current launcher disables startup migrations. The launcher still points to the previous sealed release. The [Linux pilot execution plan](docs/guides/LINUX_PILOT_EXECUTION_PLAN.md) covers the additive upgrade on a copy, release identity, and the internal-only approval gate. Fix forward under D-027. Pause on a failure, preserve the database and files, and resume after the corrected build passes on a copy. The candidate pin and pilot rehearsal are pending. The launcher now verifies the package, stops the recorded pair and checks both ports before starting the selected release. The forward switch passed on a disposable SQLite copy.

## Supplier Trade Ops boundary (2026-12-03)

**Implemented:** The Trade Ops API selects `supplier_portal` to serve supplier applications, accounts, uploads and admin review. The `discovery` selector serves supplier research routes. The existing API paths, database schema and file locations carry forward. Default and `all` still select both. Explicit Trade Ops API allowlists need `supplier_portal`; worker selection is independent. This is a same-host routing change (D-013).

## Manual supplier checklist (2026-12-03)

**Implemented:** New portal registrations require a current company profile, six document categories and an explicit submission. The console Admin reviews each required PDF and then approves the company. Three optional categories are labeled in the portal. Replacing required evidence reopens review and invalidates eligibility from that approval. After approval the Admin can share an HTTPS meeting link in portal Communications and use the supplier's submitted email or phone. Existing accounts retain their previous review path until they submit the checklist. See [supplier onboarding](docs/architecture/supplier-onboarding.md) and D-015. Supplier Managers can review onboarding evidence and stock through the Verification Center (D-017).

## Supplier catalog and inventory (2026-12-03)

**Implemented:** Suppliers can replace a catalog file, see import progress and version history, edit products and stock by reference, and mark a lot out of stock. Staff use Verified Virtual Inventory to review eligible lots for matching. The former public catalog described in D-016 was retired by D-028. Staff still use approved catalog and stock records for sourcing. See [supplier catalog and stock](docs/architecture/supplier-onboarding.md#catalog-stock-and-buyer-visibility) and D-016.

## Console roles and supplier costs (2026-12-03)

**Implemented:** Existing Admin accounts retain the Super Admin capabilities. Supplier Managers review company records, business PDFs, products and stock through the Verification Center. Finance can read verified and legacy inventory costs and download the inventory export. Sales can work with buyers and view technical inventory or matching details. Supplier costs are restricted to Finance and Super Admin. Super Admin controls console accounts, reviewer assignment and final quote approvals. Existing databases need the explicit, backed-up role migration. See [D-017](docs/DECISIONS.md#d-017--console-role-and-cost-permissions).

## Manager-controlled supplier access (2026-12-05)

**Implemented in the working tree:** In Verification Center, Supplier Managers can create a supplier from verified Pakistani facility evidence, issue or revoke a one-time invitation for an assigned supplier, activate that supplier after its current checklist is approved, and review its eligible lots. Public inventory browsing was retired by D-028; the old buyer-listings API returns HTTP 410. Supplier and stock records remain internal. The public supplier enquiry cannot create a portal account. See [D-023](docs/DECISIONS.md#d-023--supplier-managers-onboard-and-publish-for-assigned-suppliers) and [D-028](docs/DECISIONS.md#d-028--buyer-quote-requests-and-internal-inventory).

## Buyer quote requests (2026-12-06)

**Implemented in the working tree:** Buyers send a public enquiry or sign in to submit a plain quote request or a custom box specification with a 3D preview. /catalog redirects to /buyer. There is no public stock listing or buyer cart in this flow. Staff review the RFQ, assign follow-up, and select suitable stock from internal inventory. Existing accounts, requests and files are preserved. Each reviewed RFQ product line can have its own approved quotation and response outside the supervised pilot. See [D-028](docs/DECISIONS.md#d-028--buyer-quote-requests-and-internal-inventory).

## Buyer portal excludes cart ordering (2026-12-09)

**Implemented in the working tree:** Public buyers use the enquiry form or 3D box form. Invited buyers use the private portal to submit one specified quote request and follow its documents, messages and delivery. The old private cart endpoints return 410 and new requests must include a product specification. Historical cart rows remain stored but are not exposed or used. Targeted buyer portal and conversation tests passed. See [D-039](docs/DECISIONS.md#d-039--retire-buyer-cart-ordering).

## Shared sign-in and supplier invitations (2026-12-06)

**Implemented:** Staff, suppliers and buyers use the shared sign-in form with separate sessions. Staff land in the console area for their stored role. An assigned Supplier Manager or Super Admin can create a one-time setup link from Verification Center → Manage supplier access and share it privately. D-030 retired the earlier public sign-in link and supplier application. See [D-029](docs/DECISIONS.md#d-029--shared-sign-in-and-manual-supplier-invitations).

## Sales website and private customer access (2026-12-06)

**Implemented in the working tree:** The public site sells packaging and offers one quote enquiry form. Its former catalog and guest buyer pages lead to the enquiry. The public supplier application is retired, and creating a supplier application through the API requires staff permission. A Supplier Manager or Super Admin invites a customer from Buyer Conversations. They can link a guest enquiry with the same email. The customer sets their own password through a one-time link. Conversations support two-way PDF sharing and delivery updates posted by assigned staff. Records from existing accounts and earlier intake are retained. The buyer RFQ schema migration adds the four new tables. See [D-030](docs/DECISIONS.md#d-030--sales-website-and-invited-customer-access).

## Guest 3D box design (2026-12-07)

The public quote form offers an optional rotatable 3D box preview. Guests can submit dimensions in millimetres with their message. The server validates all three axes and includes the exact dimensions in the enquiry that staff review. This uses the existing quote intake and keeps account creation invite-only. See [D-031](docs/DECISIONS.md#d-031--guest-box-design-on-the-quote-form).

## Buyer document review (2026-12-07)

The assigned Supplier Manager and Super Admin can approve a customer PDF or request changes in Buyer Conversations. Customers see the latest decision and note in their private request. The system keeps prior decisions with the staff audit and checks for newer reviews before saving. Existing PDFs start pending. Apply the additive buyer RFQ migration before serving this version. See [D-032](docs/DECISIONS.md#d-032--manual-buyer-document-review).

## Supplier review scope (2026-12-07)

Supplier Managers can review records for suppliers they manage and individual records delegated by Super Admin. The same scope applies to the Verification Center queue and counts, record details, related evidence, history, PDF downloads and decisions. A record delegation grants access to that record alone. Super Admin can review any supplier. See [D-033](docs/DECISIONS.md#d-033--supplier-verification-by-assignment).

## Manual proof of delivery (2026-12-07)

Posting a Delivered update requires a staff-shared PDF from the same request. The buyer can download that proof from the private delivery timeline. Earlier updates remain available, including Delivered entries that predate proof uploads. Staff enter tracking updates and upload carrier evidence manually. Apply the additive buyer RFQ migration before serving this version. See [D-034](docs/DECISIONS.md#d-034--manual-proof-of-delivery).

## Private invoices and payment records (2026-12-07)

Finance and Super Admin can record an externally issued invoice against an accepted buyer quotation. The invoice uses the accepted total and currency. They can record confirmed receipts, see the running balance, and reverse a mistaken entry with a reason and retained history. This screens out drafts and unaccepted quotations and keeps financial records in the private Finance workspace. The supervised quote pilot still approves quotes internally. Apply the additive buyer RFQ migration before serving this version. See [D-035](docs/DECISIONS.md#d-035--private-buyer-invoice-and-payment-records).

## Current remaining work (2026-12-09)

The local private preview includes the invited-buyer request, 3D box enquiry, assigned staff conversation, PDF review, proof-of-delivery requirement, manual Finance invoice and payment ledger, staff-only shipment booking/handoff, buyer price evidence and the no-cart buyer portal flow. Browser and targeted backend verification details are in dated logs; those are disposable-copy results, not a current production acceptance. Real carrier booking, customs clearance, destination agent/broker and last-mile execution remain manual and must be confirmed for each named delivery address. Provider names in the delivery plan are candidates, not booked services.

Remaining priorities: (1) complete route-by-route RBAC, missing-Origin/CSRF and export-quote approval checks; (2) add only permitted and authorized buyer-research sources, then benchmark precision, duplicates and evidence quality; (3) configure and verify real email authentication, webhooks and suppression before any pilot send; (4) verify a real door-to-door shipment scope and written prices for a named destination; (5) decide and implement the needed Finance accounting closeout; (6) later, prepare multi-host deployment with PostgreSQL, private Cloudinary storage, API-owned writes, durable job leases, and latency/recovery rehearsals. Google Maps and Yelp pages remain blocked from generic persistent lead evidence. D-038 adds the UK to buyer scope and geography gates; permitted UK source connectors and authorization are still pending. The UR.io proxy proposal remains unverified and inactive. Proxy capacity does not authorize bypassing source rules or disguising automated requests.

## RBAC status (2026-12-09)

The staff roles are Super Admin (`admin`), Supplier Manager, Sales and Finance. The shared frontend/backend role sets agree for supplier review, buyer invitation/document review, buyer work/conversations and supplier-cost access. Supplier Manager onboarding/review, stock/catalog review, invited buyer work and Finance invoice/payment records exist. On 2026-12-09 the provider-off disposable browser workflow passed supplier onboarding, catalog replacement, product/stock edits, buyer invitation and document review, cost-export allow/deny checks, Finance invoice/payment correction, and shipment milestones through proof of delivery. It used synthetic fixtures and mock email, not business records. Ten focused backend suites passed 183 tests with one dependency warning. The Next.js console proxy now rejects browser mutations with a missing or cross-origin Origin header; its current-code browser regression check is running. Direct backend mutations still allow missing Origin for server-to-server compatibility, so network isolation and internal-call trust remain part of the audit. The complete route matrix and full live-to-draft export quote approval route still need verification. RBAC is **partly implemented, not fully audited**. Finance is manual operational recordkeeping, not a complete accounting system.

## Buyer source restrictions (2026-12-08)

The shared generic crawler rejects Google Maps and Yelp listing URLs, including short Google Maps links. These sites are not persisted as buyer-lead evidence through ordinary web crawling. A dedicated provider requires terms that permit the intended lead-generation use and data retention; API access alone does not grant that permission. See [Google Places policies](https://developers.google.com/maps/documentation/places/web-service/policies) and the [Yelp Places FAQ](https://docs.developer.yelp.com/docs/places-faq). No proxy or IP rotation is configured for scraping.

## Buyer price evidence (2026-12-09)

**Implemented in the working tree:** Assigned Super Admin and Sales can record buyer-provided price evidence against an RFQ after its buyer document is approved. Public references require staff confirmation of permitted commercial use and retention; restricted Google Maps and Yelp URLs are rejected. A second assigned staff member must approve or reject the immutable record. It is private staff comparison context and does not set or change quote pricing; no source is fetched. Targeted backend tests and the local browser flow passed. A live market price feed and truth verification remain unimplemented.

## Local data cleanup (2026-12-06)

The working SQLite database and the running local preview copy passed integrity and foreign key checks. Both had zero buyer, supplier, stock, enquiry and quotation records. The preview uses the administrator configured in the workspace. Earlier QA administrator records were removed from the working preview database. Archived backups and release snapshots are retained. The console hides empty demo and test counters, and the isolated supplier browser test now removes its temporary data after stopping both app processes.

## Supplier lead screening (2026-12-03)

**Implemented:** Deterministic Supplier Discovery now screens for the company's own packaging manufacture and evidence of a Pakistani base or facility. It distinguishes exports to Pakistan from manufacturing there, reads structured Pakistan addresses, and recognizes common Urdu manufacturing and product cues. Leads still require human review. See the [supplier lead quality notes](backend/agents/supplier_discovery/context/lead-quality.md) and the [offline results](docs/log/2026-12-03.md).

## Business and product

Cardboard Package is a Lahore-based export trader and direct counterparty. It sources from Pakistani packaging manufacturers, sells to international buyers, and earns the spread between its selling price and purchase plus fulfillment costs. Suppliers hold the physical stock. The internal virtual inventory supports sourcing and quoting, and the public site collects enquiries. Product families include corrugated and shipping cartons, appliance and electronics boxes, food and beverage cartons, produce crates, and kraft paper bags. Geography starts with Pakistan supply and foreign destinations, with Karachi and Port Qasim referenced in the product material.

The intended deal flow is supplier evidence → qualification → review and publish offers → confirm availability → qualify buyer/RFQ → shortlist offers → obtain evidenced freight and cost → approve quote → review exact communication → follow up and close. Capture dimensions and units, ply/board/GSM/print, quantity, MOQ, availability and lead time, supplier quote and validity, trade term and named destination, delivery dates, freight and currency. Grade or rank options and preserve source evidence. Buyers should receive buyer-facing prices and terms with supplier identities, supplier costs and margins kept internal. The 48-hour offer, broad input-format support, and inspection/freight/paperwork promises require commercial sign-off. See [VISION](docs/guides/VISION.md), [public content](frontend/lib/content.ts), and the [archived buyer requirements](docs/archive/specs/buyers.MD).

**Operating decision (D-014):** CardboardTrade contracts with and invoices the buyer as the seller. The team handles domestic factory onboarding, purchasing and coordination manually for now. The supplier portal is optional in this phase. Share mandatory factory/origin evidence with the appropriate broker, importer or authority. See the [export document checklist](docs/guides/EXPORT_DOCUMENT_CHECKLIST.md).

## Repository and architecture

| Path | Purpose |
|---|---|
| `frontend/app/` | Next App Router public landing page, request form endpoint, authenticated console pages, server actions and agent API proxies |
| `frontend/components/`, `frontend/components/console/` | Public site and operational dashboards. `public/` serves assets and `video/` holds promotional film sources |
| `frontend/lib/trade/` | SQLite bootstrap, auth, seed data, inventory, pricing, Excel, matching and draft-only legacy sendouts |
| `frontend/data/` | Default local persistent DB, files and outbox. Treat as business data |
| `backend/main.py`, `run.py`, `agents/` | FastAPI composition, routes, migrations and lifecycle. Per-agent services, SQL, policies and worker logic |
| `backend/buyer_foundation/` | Buyer contracts, permissions, prompts/provider interfaces, audit and event schema. Some abstractions are scaffolding |
| `backend/tests/`, `frontend/scripts/` | Pytest fixtures, Playwright browser/build scripts and separately named live diagnostics |
| `scripts/`, `start-local.ps1` | Integrity verification, public research ingestion, and Windows process helpers |
| `docs/`, `deliverables/` | Architecture, guides, decisions, open questions, change log, templates and archives. Deliverables hold deployment evidence, agent QA, research workbooks and sample supplier templates |
| `.claude/`, `CLAUDE.md` | Development-assistant instructions and Explorer/Executor definitions. These are distinct from the application agents |

Stack from the manifests: Next.js 16.4.6-range, React 19.1, TypeScript 5, Tailwind/PostCSS 4, Motion, Lucide, better-sqlite3, ExcelJS and Nodemailer for local message artifacts. Python FastAPI/Uvicorn, Pydantic 2, sqlite3, LangGraph, Crawlee/BeautifulSoup, BrowserForge, HTTPX, Google Gen AI, RapidFuzz, openpyxl, pypdf, defusedxml, multipart and dotenv. Pytest, Playwright and ESLint support QA. Python 3.9 is the last recorded test runtime.

Browser → Next.js (normally :3000) → same-origin console route proxy → FastAPI (normally :8000). Both processes share the same SQLite file and relevant local file storage. Next also handles authentication, public intake and legacy pages directly. FastAPI owns agent mutations and governed legacy writes. Deploy with persistent storage and one coordinating backend process until worker election and concurrent recovery are proven. `X-Trade-Database` fingerprints the resolved DB path for mismatch detection on selected proxy/write paths. See [main.py](backend/main.py), [frontend DB](frontend/lib/trade/db.ts) and [architecture](docs/architecture/overview.md).

## Runtime agents and status

All ten named agents have backend-connected local implementations. The frontend and backend registries contain descriptions and rely on service APIs for operational metrics. Use mounted route, dashboard component and test coverage to establish capability. Live provider use requires separate configuration, authorization and real evidence.

| Agent / console ID | Workflow and status |
|---|---|
| Supplier Discovery / `supplier-discovery` | Converts public seller requests, seeds and bounded search/crawls into category-filtered evidence, deduplicated candidates and job reports. Admin review can link or promote leads. Rotating scheduled searches, pause/resume, cancellation, cache and provider budgets are implemented. |
| Supplier Qualification / `supplier-qualification` | Queues research, supplier evaluation, evidence review and market-price comparison. Records provenance and AI usage. Admin qualification/verification controls supplier state. Gemini can assist extraction/evaluation, with separate settings for workloads and paid analysis. |
| Supplier Catalog Intake / `supplier-catalog` | Accepts supported supplier files, parses/normalizes rows and maps fields deterministically or through gated Gemini. Preserves original rows, review decisions and mappings. Admin approval and publication establish source-backed versioned offers for eligible suppliers. |
| Supplier Stock Monitor / `supplier-stock` | Tracks watches, freshness policies, contacts and request/reply jobs. Parses email and attachments into reviewable stock-change proposals. Approved changes update the catalog and invalidate dependent matching work. Also hosts the draft, inbound, and RFQ email workspace. |
| Buyer Discovery / `buyer-discovery` | Runs bounded research by market, products, industry and buyer kind, gathers page evidence, scores and deduplicates candidates, tracks missing information and job diagnostics. Human review links or creates shared buyer records. Live mode, AI and scheduled runs have separate gates. Export Quotations is a separate module within this dashboard. |
| Buyer RFQ Triage / `buyer-rfq` | Imports enquiries and RFQ files, extracts fields deterministically, flags ambiguity, and tracks revisions, decisions, clarifications and replies. Accepted requirements can feed matching. Email workspace also has its own deterministic ingestion adapter. |
| Buyer Intent Signals / `buyer-intent` | Scans versioned buyer sources such as enquiries, RFQs and buyer activity. Rules classify purchase, timing, delivery, pricing, negotiation and other signals. Optional AI, human priority review, change detection and follow-up/handoff records are implemented. |
| Buyer Match Assistant / `buyer-matching` | Imports reviewed RFQ or intent requirements and supported enquiries. Normalizes requirements, checks versioned verified offers, scores fit, and records candidate allocations, shortlists, decisions and invalidations. Outputs internal sourcing proposals. Reservations and external quotes are outside this agent. |
| Pricing & Margin Guard / `ops-pricing` | Deterministically validates sourced costs, freight, FX, quantity/MOQ, offer freshness and margins. Supports approved multi-allocation coverage, review, quote authorization and immutable draft binding. |
| Policy & Data Guard / `ops-compliance` | Evaluates versioned policy for permissions, provenance, confidentiality and commercial communications, with findings and audit. Coverage varies by entry point, and unconfigured actions can pass. |

Source entry points are under [backend/agents](backend/agents). The detail route maps IDs to live views in [the console agent page](frontend/app/console/(app)/admin/agents/[id]/page.tsx).

## Console, API and permissions

- Public `/` contains the buying/selling landing page, products, promotional video and request form. `POST /api/request` stores pending enquiries and seller intake provenance. Public visitors have no trading console account.
- Signed-in Admin and Sales users can use `/console`, Inventory, List Upload and detail pages, Vendors/Buyers and details, Enquiries, and Sendouts. Sendouts step through listing selection, buyer selection, compose/test, and local Outbox generation, with tracking. Historical uploads stay viewable. Governed publication uses Catalog Intake. Template, protected stored-file download, inventory export and logout live under `/api/console`.
- Admin pages include Pricing & Freight, Users, AI Control Center and Email Operations. The Buyer Intent and Matching detail pages allow Sales to view, with Admin-only protected mutations. Backend buyer discovery/RFQ guards generally allow authenticated reads and gate mutations. Governed vendor, buyer, contact, user and settings writes go through FastAPI legacy adapters with Admin checks.
- `cp_session` ties frontend and backend to shared `users`/`sessions`. Supplier-side guards enforce route permissions and validate supplied Origin. Six buyer/operations proxies delegate auth to FastAPI (buyer discovery, export quotes, RFQ, intent, matching, operations). Review per-route rules before extending access. The signed-in inventory export requires Finance or Super Admin.
- FastAPI prefixes under `/api/v1/` are `discovery`, `qualification`, `catalog`, `stock` (including `drafts`, `email-workspace`, `workflow-console`), `buyer-discovery`, `buyer-rfq`, `buyer-intent`, `buyer-matching`, `operations` (including `legacy`) and `export-quotes`. Console proxies generally mirror prefixes under `/api/console/`. Routers expose summaries, jobs/leads/evidence, settings and lifecycle actions where relevant. Other endpoints include `/health`, `/runtime/email-operations`, `/api/v1/agents` (registry metadata), and `POST /api/v1/stock-hooks/resend` (provider webhook). See [console route map](frontend/app/console/README.md) and [master API inventory](docs/guides/PROJECT_MASTER_DOCUMENTATION.md#route-inventory).

## Persistence, dependencies and background work

`TRADE_DATA_DIR` must resolve to the same directory in both services. Default `frontend/data/trade.db`. Next initializes legacy tables and seed fixtures. FastAPI expects the DB to exist. WAL, foreign keys, short connections, SQLite transactions/claims, unique keys and revisions underpin local consistency. Back up and verify before migrations. Keep canonical business data intact and use disposable DBs for tests. The [DB guide](docs/architecture/shared-db.md) lists exact schema sources. Key boundaries:

| Data groups | Owner and links |
|---|---|
| `users`, `sessions`, `login_attempts`, `settings`, `enquiries`, `vendors`, `items`, `uploads`, `buyers`, `contacts`, `buyer_events`, `sendouts*`, `origins`, `freight_lanes` | Next bootstrap SQL in `db.ts`. Legacy records are shared by agents. |
| `discovery_*`, `qualification_*`, `catalog_*`, `stock_*` | Supplier leads/jobs/evidence/schedule, qualification jobs/prices/AI controls, import rows/products/audit, and stock requests/messages/proposals/events. Shared vendor and catalog IDs connect these. |
| `email_draft*`, approvals, send attempts and audit, `email_message_state`, `email_rfq_processing` | Stock package inline migrations. Draft revisions/recipients/attachments and approvals are persisted separately from inbox processing. |
| `buyer_workflow_*`, `buyer_audit_log`, `buyer_discovery_*`, `buyer_rfq*`, `buyer_intent_*`, `buyer_match_*` | Foundation and buyer SQL scripts. Research evidence, RFQ revisions, intent source versions, match requirements/jobs/allocations and invalidations reference shared records. Matching queries upstream tables directly. |
| `ops_policy_versions`, `ops_evaluations`, `ops_decisions`, `ops_audit` | Operations SQL and policy helpers. Quote decisions and evidence bind to approved drafts. |
| `export_records`, `export_audit` | Export Quotes JSON record payloads and audit. Separate verified-backup migration in `export_quotes/migration.py`. Startup mounts routes without running this migration, so absent tables cause 503. Database installation status was unverified. |

Cross-agent links are imports, shared SQLite state, versioned records and persisted notices, with no separate message broker. Supplier Discovery houses shared connection/auth/search utilities, Qualification houses Gemini, Operations supplies policy enforcement, and stock/catalog updates feed matching invalidations. Buyer foundation supplies contracts and audit, while some generic events/provider interfaces remain unused by main workflows.

FastAPI lifespan migrates modules, then recovers interrupted work and starts Supplier Discovery scheduling, qualification/catalog/stock workers, Buyer Discovery scheduler registration, and intent/matching workers. Discovery uses persisted schedule and budget, normally a 48-hour cadence where enabled, with five-second polling. Buyer Discovery needs explicit live and schedule authorization. Matching can be dispatched by both a route background task and its worker loop. Recovery is workflow-specific, including interruption failures requiring explicit retry. RFQ, email and discovery also use request-triggered work. Operations and Export Quotes are synchronous, with no dedicated scheduler. `CARDBOARD_RECOVERY_MODE=1` skips lifespan recovery and loops after migrations. It still allows migrations and authorized request-triggered actions. Saved settings and currently running workers are distinct. Check [worker handoff](deliverables/deployment/WORKERS_AND_SCHEDULERS.md) before enabling any schedule.

## Workflow details and commercial boundaries

- **Discovery and inventory.** Public seller submissions, curated sources and bounded web search create leads with provenance. Supplier qualification and row review precede approved catalog publication. Legacy inventory can include seeded/modelled lots alongside real public-company research. Distinguish evidence-backed and current catalog offers from demo pricing or stale stock. Supported parsers vary by workflow. Deterministic RFQ parsing covers CSV/XLSX/PDF/DOCX/TXT. Photo/OCR and arbitrary document layouts need separate validation.
- **International demand.** Buyer Discovery can scope queries by product, market, city/country, industry and buyer type. Quota-aware DuckDuckGo via SerpApi and optional configured SearXNG are implemented. Crawled public pages provide company/contact and packaging-need evidence. Apply supplier exclusions and review buyer role, geography, missing fields and duplicates before promotion. No fallback paid search after provider failure in this path. Coverage of new markets, foreign-language evidence and real prospect conversion remain to prove.
- **Email and RFQ.** Email Operations provides database-backed inbox, drafting, classification, RFQ processing, approvals, outbox and audit surfaces. Inbound Resend processing is gated and checks webhook provenance, correlates replies, deduplicates events and can quarantine attachments. Stock replies can stage stock proposals. Buyer messages can stage an RFQ and reply draft. Review structured requirements and missing facts before matching or replying. Drafts carry immutable approved revision, exact recipients and attachment evidence, and explicit send confirmation, attempt claims and idempotency. Reconcile unclear provider results before retry. Legacy Sendouts only generate local `.eml`. Stock mock mode and controlled fixtures cover parts of the email pipeline. Live sending and inbound activation require separate provider and operational approval.
- **Pricing policy (D-009, decided 2026-12-02).** Gross margin of 7–12% after every door-to-door cost: price = delivered cost ÷ (1 − m). The backend (`core/profit_policy.py`) and the frontend (`pricing-math.ts`) share this one rule, and it cannot be changed in the app.
- **Door-to-door (D-010).** An approvable sales quote needs DAP, DPU or DDP. The admin-verified logistics quote must include final delivery, plus customs clearance and duties on DDP.
- **Legacy freight/pricing.** `frontend/lib/trade/pricing.ts` uses supplier PKR/USD prices, FX, bundle dimensions/weight or modelled knock-down carton geometry, inland and port charge per CBM, and fixed 40HC lane/transit settings. EXW → FOB → CFR by ocean volume share, with the 7–12% gross margin held in the band. These are indicative estimates that exclude destination customs and delivery, never binding quotes.
- **Operations pricing.** Compare proposed sell price with evidenced landed allocations. Profit = sell price − landed cost. Gross margin = profit ÷ sell price. Quantity, units, FX, minimum margin, MOQ and freshness can block approval. Authorization and draft binding belong here.
- **Export Quotations.** Admin records carriers/forwarders, shipment requests, freight quotes and internal sales drafts. `/api/v1/export-quotes` exposes summary, records, provider/request/freight/sales creation and review. Implied billable bases include route, CBM, weight/measure, container, actual kg, metric ton and volumetric chargeable kg. Validate minimum units, duplicate charge keys, validity, Incoterm payer, dated USD/PKR FX, seller versus buyer costs, supplier MOQ and approved shortlist evidence. Decimal pricing uses gross margin, cost ÷ (1 − margin), inside the 7–12% band (D-009), with upward selling-price rounding. Approval needs door-to-door verified legs (D-010). No carrier API, automatic freight solicitation, or external dispatch in this module. See [pricing source](backend/agents/export_quotes/pricing.py) and [approval source](backend/agents/export_quotes/api.py).
- **Negotiation and fulfillment.** Intent rules can detect discount/negotiation language. Keep quote revisions, discount/volume concessions, minimum acceptable margins, approval authority, buyer delivery obligations and validity explicit. Human-led negotiation, revised-offer acceptance, order/contract lifecycle, live booking, payments and shipment execution remain product work or operational processes outside the implemented quote flow.

## Integrations and configuration names

Operational values belong in private configuration. These are names only. See [backend example](backend/.env.example), [frontend notes](frontend/README.md) and [provider handoff](deliverables/deployment/EXTERNAL_PROVIDERS.md).

| Area | Variables |
|---|---|
| Shared/local | `TRADE_DATA_DIR`, `CARDBOARD_RECOVERY_MODE`, `CONSOLE_ADMIN_PASSWORD`, `CONSOLE_ADMIN_EMAIL`, `MAIL_FROM`, `NODE_ENV` |
| Next proxies | `AGENTS_API_URL`, `BACKEND_URL`, `BUYER_DISCOVERY_BACKEND_URL` (also Export Quotes), `BUYER_INTENT_BACKEND_URL`, `BUYER_MATCH_BACKEND_URL`, `OPERATIONS_BACKEND_URL` |
| Supplier discovery / web / SerpApi | `SERPAPI_API_KEY`, `DISCOVERY_SEED_URLS`, `DISCOVERY_ALLOWED_DOMAINS`, `DISCOVERY_SOURCE_POLICY`, `DISCOVERY_MAX_PAGES`, `DISCOVERY_ADMIN_ORIGINS`, `DISCOVERY_MONTHLY_SEARCH_LIMIT`, `DISCOVERY_RESERVED_SEARCHES`, `DISCOVERY_SEARCH_CACHE_SECONDS`, `DISCOVERY_SCHEDULE_SECONDS`, `DISCOVERY_SCHEDULE_PRODUCT`, `DISCOVERY_SCHEDULE_CITY`, `DISCOVERY_SCHEDULE_KEYWORDS`, `DISCOVERY_TEST_MODE` |
| Buyer discovery and AI | `BUYER_DISCOVERY_SEARXNG_URL`, `BUYER_DISCOVERY_LIVE_ENABLED`, `BUYER_DISCOVERY_AI_AUTHORIZED`, `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED`, `BUYER_INTENT_AI_AUTHORIZED`, `BUYER_MATCH_AI_AUTHORIZED` |
| Gemini, qualification and intake | `GEMINI_API_KEY_1` through `GEMINI_API_KEY_15` (slot policies apply), `GEMINI_MODEL`, `GEMINI_API_VERSION`, `GEMINI_QUOTA_REVIEWED_AT`, `QUALIFICATION_ADDITIONAL_AI_ENABLED`, `QUALIFICATION_MAX_JOB_USD`, `CATALOG_GEMINI_KEY_NAME`, `CATALOG_GEMINI_FREE_TIER_CONFIRMED`, `CATALOG_ALLOW_DEMO_INPUT`, `STOCK_GEMINI_KEY_NAME`, `STOCK_GEMINI_FREE_TIER_CONFIRMED` |
| Resend and attachment handling | `RESEND_API_KEY`, `STOCK_MAIL_FROM`, `STOCK_REPLY_TO`, `STOCK_EMAIL_MODE`, `STOCK_ENVIRONMENT`, `STOCK_RESEND_DOMAIN_VERIFIED`, `STOCK_LIVE_SEND_AUTHORIZATION`, `STOCK_INBOUND_AUTHORIZED`, `STOCK_WEBHOOK_SECRET`, `STOCK_TRUSTED_AUTHSERV_ID`, `STOCK_REQUIRE_MALWARE_SCAN`. Optional ClamAV executable integration. |

`DISCOVERY_SEARCH_PROVIDER` is documented in the example without a corresponding active selector. `BUYER_SEARCH_PROVIDER`, `BUYER_CRAWLEE_ENABLED`, `BUYER_EMAIL_MODE` and unnumbered `GEMINI_API_KEY` occur in foundation provider scaffolding. The active Gemini gateway has a distinct backend dotenv reader and workload key rules. Buyer AI shares supplier evaluation quota on slot 1. Some active flags are absent from the example.

## Evidence, known issues and next decisions

- **Latest recorded backend run:** 422 passed on Python 3.9 in about four minutes on 2026-11-25. A prior Email/RFQ handoff recorded 402 backend tests, 84 targeted tests, passed compilation, TypeScript, ESLint, Next production build, authenticated Chromium and two recovery restarts. These are dated acceptance results, and live provider work was outside that local acceptance. The test suite and browser fixtures were inspected for this handoff. No services, tests, providers, schedulers or database commands were executed. [Nov 25 log](docs/log/2026-11-25.md) · [Email/RFQ handoff](deliverables/deployment/EMAIL_RFQ_WORKSPACE_HANDOFF.md)
- **Historical data preservation:** the Supplier Discovery repair handoff records a final strict comparison differing from its original baseline, involving draft additions, a schedule row and a search ledger snapshot. Treat earlier preservation reports as scoped to their own runs. [Repair handoff](deliverables/deployment/SUPPLIER_DISCOVERY_REPAIR.md)
- **Known limitations:** missing automatic Export Quotes migration, overlapping RFQ extraction paths, inconsistent auth/Origin and proxy choices, optional attachment scanning and draft scan gap, policy default allow on unmatched actions, no general reference production run across all ten agents, and a default search reserve exceeding the monthly default. Validate suspected duplicate review resets, match clarification recovery, worker failure handling and RFQ extraction status behavior with focused tests. Some old UI components remain. [Open questions](docs/OPEN_QUESTIONS.md)
- **Recent restructuring:** moved root results into `docs/archive/root-results/`, buyer specs into `docs/archive/specs/`, and vision/developer/runbook/review material into `docs/guides/`. Added architecture, decisions, open questions, log, templates, module READMEs and focused context files. Added Claude development guidance and cleaned ignore entries. The documentation pass is distinct from concurrent working-tree feature changes such as Export Quotes, buyer discovery improvements, dashboard connectivity and Email/RFQ work. [Change log](docs/log/2026-11-25.md) · [Decisions](docs/DECISIONS.md)
- **Priority 1:** decide Export Quotes migration ownership and prove fresh/upgrade paths with a disposable DB. Define the per-route authorization and Origin matrix, Sales export policy, policy default/auditing, draft approval separation, and attachment scanning standard.
- **Priority 2:** agree on one RFQ intake contract, durable worker dispatch/recovery, ownership of shared auth/DB/provider code, canonical stock freshness and retention, and consistent env documentation and search budgets. Verify fixes on a supported Python runtime, then run an isolated end-to-end lifecycle and restart drill.
- **Priority 3:** confirm target countries/products and verified buyer coverage, production sender domain and provider allowances, quote validity and FX sources, supported Incoterms and freight evidence, margin and discount authority, and how negotiation/acceptance hands off to order execution. Validate against real approved evidence in controlled staging before commercial activation.
