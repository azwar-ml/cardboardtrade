# Cardboard Trade — Project Master Documentation

> **Snapshot from 2026-11-24 (moved here 2026-11-25).** A full handbook of the project at that date. The living docs are now [CLAUDE.md](../../CLAUDE.md) and each module's README.md and context/ files. If this file disagrees with them, trust the module docs and the code.

> **Document purpose.** This is the repository-level technical and operational handbook for Cardboard Trade / Cardboard Package. It was prepared from a read-only audit of source, schemas, scripts, tests, and deployment handoffs on **2026-11-24**. It does not change application code, the canonical database, schedules, credentials, providers, or processes. Where a claim is based on a historic handoff rather than a new execution, that is explicitly stated.

## Table of contents

1. [Purpose, scope, and status vocabulary](#1-purpose-scope-and-status-vocabulary)
2. [Business and public website](#2-business-and-public-website)
3. [Technology stack](#3-technology-stack)
4. [Repository map](#4-repository-map)
5. [Architecture](#5-architecture)
6. [Agent directory](#6-agent-directory)
7. [Supplier operations](#7-supplier-operations)
8. [Buyer operations](#8-buyer-operations)
9. [Email Operations](#9-email-operations)
10. [Operations guards](#10-operations-guards)
11. [Extraction and matching](#11-extraction-and-matching)
12. [Database](#12-database)
13. [API reference](#13-api-reference)
14. [Security and authorization](#14-security-and-authorization)
15. [Local development](#15-local-development)
16. [External providers](#16-external-providers)
17. [Testing and QA](#17-testing-and-qa)
18. [Schedulers, recovery, and operations](#18-schedulers-recovery-and-operations)
19. [Deployment and readiness](#19-deployment-and-readiness)
20. [Troubleshooting](#20-troubleshooting)
21. [User guides](#21-user-guides)
22. [Capability matrix and roadmap](#22-capability-matrix-and-roadmap)
23. [Glossary and appendices](#23-glossary-and-appendices)

## 1. Purpose, scope, and status vocabulary

Cardboard Trade is an internal B2B trading workflow platform paired with a public Cardboard Package marketing and enquiry site. Its intended commercial flow is to collect packaging supply and demand information, validate source evidence, route human decisions, and prepare controlled supplier/buyer communications. It is **not** a public marketplace and should not be represented as a live stock exchange.

The public positioning in [README.md](../../README.md), [VISION.md](VISION.md), and [frontend/lib/content.ts](../../frontend/lib/content.ts) describes a Lahore-operated intermediary/direct-counterparty model for Pakistani packaging manufacturers and international buyers. The internal console preserves approval gates around suppliers, catalog publication, RFQs, matching, pricing, and outbound commercial mail.

### Status vocabulary

| Term | Meaning in this repository |
|---|---|
| Implemented | Source code and a database/API/UI path exist. It does **not** prove a live provider or production process is available. |
| Configured | Environment/configuration values are present; credentials are never documented here. |
| Enabled | A saved policy or scheduler permits an action. It is separate from whether a worker is running. |
| Live | The Control Center green badge means the relevant backend summary endpoint responded. It does **not** mean an agent is executing or a schedule is enabled. |
| Needs Review | A deterministic workflow has deliberately stopped for an authorized human decision. |
| Recovery mode | `CARDBOARD_RECOVERY_MODE=1`; migrations run at startup but worker/scheduler startup is skipped. |
| Not verified | No source or current safe evidence proves the assertion. |

## 2. Business and public website

### 2.1 Business scope

The public site describes international sourcing and sale of corrugated cartons, appliance/electronics boxes, food and beverage packaging, fruit/vegetable crates, and kraft paper bags. The content also mentions 3–7 ply products, board/GSM/print/dimensions, export lanes from Pakistan through Karachi and Port Qasim, and buyer requirements such as destination port and target date. These are marketing statements; comments labelled `CONFIRM` in [frontend/lib/content.ts](../../frontend/lib/content.ts) flag commercial claims that require business validation.

`Vanilla Steel` is **not an implemented Cardboard Trade subsystem or provider**. [README.md](../../README.md) says the landing page and console were modelled on how `vanillasteel.com` presents steel trading, adapted to cardboard/paper packaging. No source audit evidence establishes a data, credential, API, customer, or operational integration with Vanilla Steel.

### 2.2 Public sitemap and journeys

The root page is assembled by [frontend/app/page.tsx](../../frontend/app/page.tsx):

| Route/anchor | Component | Visitor purpose |
|---|---|---|
| `/` / top | `Header`, `Hero` | Brand, primary buy/sell entry points |
| `#products` | `Products`, `ProductMarquee` | Packaging families and product examples |
| explanatory sections | `ModernTouch`, `Comparison`, `BuyerSeller`, `SmartMatching` | Trading model, buyer/seller journey, matching narrative |
| export section | `ExportMap` | Stated regions and ports |
| FAQ | `Faq` | Commercial positioning and common questions |
| `#contact` | `ContactForm` | Buying request, selling request, or general enquiry with files |
| `/console/login` | protected-console login | Staff authentication |

The responsive navigation is defined in [frontend/components/Header.tsx](../../frontend/components/Header.tsx). Public requests are submitted as multipart form data to `POST /api/request` by [frontend/components/ContactForm.tsx](../../frontend/components/ContactForm.tsx). The Next route validates and stores the request using the frontend-side trade data implementation; the legacy migration imports `requests.json` into the `enquiries` table when applicable. The request is not automatically a qualified supplier, approved RFQ, or published offer.

### 2.3 Admin sitemap

Protected console pages under `frontend/app/console/(app)/` include overview, inventory, uploads, vendors, buyers, enquiries, buyer sendouts/tracking, pricing, users, ten-agent control center, and Email Operations. The Control Center is `/console/admin/agents`; individual agent pages use `/console/admin/agents/[id]`; Operations are `/console/admin/agents/ops-pricing` and `/console/admin/agents/ops-compliance`; Email Operations is `/console/admin/email-operations`.

## 3. Technology stack

| Layer | Verified technology | Role and source |
|---|---|---|
| Frontend | Next.js `16.4.6`, React `19.1.0`, TypeScript `^5` | App Router, UI, server-side proxy routes; [frontend/package.json](../../frontend/package.json) |
| UI | Tailwind CSS `^4`, Motion `12.23.12`, Lucide React | Styling, animation, icons |
| Frontend storage/legacy console | `better-sqlite3 11.10.0`, ExcelJS `3.4.0`, Nodemailer `10.5.0` | Existing trading console, files, workbook/SMTP-compatible functions |
| Backend | Python, FastAPI `>=0.115,<1`, Uvicorn `>=0.34,<1`, Pydantic `>=2.8,<2.12` | Typed API and validation; [backend/main.py](../../backend/main.py) |
| Persistence | SQLite | Canonical local file is `frontend/data/trade.db`; backend uses shared connection helpers and additive schema initialization |
| Agent orchestration | LangGraph `0.6.11` | Present for buyer matching workflow infrastructure; bounded deterministic transactions remain outside LLM decisions |
| AI adapters | `google-genai 1.47.0` | Optional Gemini use for selected qualification/catalog/intent/matching workloads; never required for critical deterministic gates |
| Extraction/matching | `openpyxl 3.1.5`, `pypdf 6.21.4`, `defusedxml 0.7.1`, RapidFuzz `>=3.13,<4` | Spreadsheet/PDF parsing, defensive XML handling, normalized matching |
| Crawling/search | Crawlee BeautifulSoup `0.6.12`, Browserforge `1.2.3`, HTTPX `0.28.1` | Guarded public research, robots/network checks, provider calls |
| Test/tooling | pytest, Playwright `1.49.1` declared; ESLint 9 | API, fixture, browser, lint/build checks |

Historic handoff [deliverables/deployment/OPERATIONS_TECHNICAL_DESIGN.md](../../deliverables/deployment/OPERATIONS_TECHNICAL_DESIGN.md) recorded a particular workstation’s installed versions (including Python 3.9.13 and Node 24.13.0). Treat package manifests and the active local runtime—not that historic observation—as authoritative when provisioning.

## 4. Repository map

```text
.
├── frontend/                         Next.js public site and protected console
│   ├── app/                          App Router pages and same-origin API proxies
│   ├── components/                   public sections and console dashboards
│   ├── lib/trade/                    legacy console/auth/inventory/request services
│   ├── scripts/                      Playwright and build/acceptance tools
│   ├── data/trade.db                 canonical local SQLite database (do not commit/copy casually)
│   └── public/                       brand assets, images, video
├── backend/
│   ├── main.py                       FastAPI app, lifespan, routers, health
│   ├── agents/                       supplier, buyer, stock, operations workflows
│   ├── buyer_foundation/             buyer events, shared contracts/permissions/storage
│   ├── tests/                        pytest suites and controlled QA servers
│   ├── migrate_sqlite.py             guarded legacy/additive migration utility
│   └── .env.example                  names only; no usable secret
├── scripts/                          integrity and data migration helpers
├── deliverables/deployment/          existing handoffs, readiness, issue matrix
├── start-local.ps1                   safe local launcher and fingerprint check
├── README.md                         short orientation (contains historic/demo guidance)
├── DEVELOPER_GUIDE.md                earlier technical guide
└── PROJECT_MASTER_DOCUMENTATION.md   this handbook
```

Important source boundaries:

* `backend/main.py` runs all migrations and conditionally starts workers in its FastAPI lifespan.
* Each agent has an `api.py`, storage/schema modules, and where appropriate workflow, parser, provider, or AI modules under `backend/agents/`.
* `frontend/app/api/console/*/[...path]/route.ts` forwards authenticated browser requests to FastAPI; a frontend proxy is not authorization.
* [scripts/verify-business-integrity.py](../../scripts/verify-business-integrity.py) provides snapshot/compare tooling for canonical-data protection.

## 5. Architecture

### 5.1 Overall system

```mermaid
flowchart LR
  Visitor[Public visitor] --> Web[Next.js public site :3000]
  Admin[Authenticated Admin/Sales] --> Console[Next.js protected console :3000]
  Web --> Request[POST /api/request]
  Console --> Proxy[Same-origin API proxy]
  Proxy --> API[FastAPI :8000]
  API <--> DB[(SQLite trade.db)]
  API --> Workers[Controlled workers/schedulers]
  Workers --> DB
  API -. optional, authorized .-> Gemini[Gemini]
  API -. guarded .-> Search[SerpApi / public web]
  API -. guarded .-> Mail[Resend / mock outbox]
```

The browser normally talks to Next.js on port 3000. Console proxy routes forward the session cookie to FastAPI on loopback port 8000. FastAPI independently authenticates and authorizes every protected API action before using the same canonical SQLite file. Workers persist their state, events, jobs, and audit records rather than relying only on process memory.

### 5.2 Request and persistence flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js proxy
  participant F as FastAPI
  participant D as SQLite
  B->>N: authenticated /api/console/... request
  N->>F: forward request and cp_session
  F->>D: validate actor, state, policy, idempotency
  alt permitted
    F->>D: immediate transaction + audit/event
    F-->>N: typed JSON
  else blocked/review required
    F->>D: persist guard/audit when applicable
    F-->>N: 401/403/409/422 JSON
  end
  N-->>B: result/error
```

FastAPI’s Pydantic models reject malformed payloads with HTTP 422. State-changing flows generally use SQLite `BEGIN IMMEDIATE`, explicit uniqueness constraints, immutable history tables, or source fingerprints. A client-side hidden button is never the permission boundary.

### 5.3 Supplier and buyer orchestration

```mermaid
flowchart LR
  SD[Supplier Discovery] --> SQ[Qualification]
  SQ --> CI[Catalog Intake]
  CI --> INV[Approved catalog / inventory eligibility]
  INV --> SM[Stock Monitor]
  BD[Buyer Discovery] --> RFQ[RFQ Triage]
  RFQ --> BI[Intent Signals]
  RFQ --> BM[Match Assistant]
  BI --> BM
  INV --> BM
  BM --> PG[Pricing & Margin Guard]
  PG --> PDG[Policy & Data Guard]
  SM --> Email[Email Operations]
  Email --> RFQ
```

These arrows mean persisted handoffs and eligibility checks, not automatic approval. The matching engine deliberately excludes legacy/demo/unverified inventory and returns `NO_VERIFIED_INVENTORY` when prerequisites are absent.

### 5.4 Authentication and recovery

```mermaid
flowchart TD
  Login[Console login] --> Session[(sessions)]
  Session --> Role{Role / active user}
  Role -->|admin| AdminAPI[Admin agent routes]
  Role -->|sales scoped| BuyerAPI[Selected buyer routes]
  Role -->|other| Deny[401/403]
  Start[FastAPI startup] --> Migrate[Additive migrations]
  Migrate --> Recovery{CARDBOARD_RECOVERY_MODE=1?}
  Recovery -->|yes| APIs[Serve APIs; no workers]
  Recovery -->|no| Recover[Recover queued state + start workers]
```

## 6. Agent directory

The ten Control Center cards are defined through [frontend/components/console/AgentOverview.tsx](../../frontend/components/console/AgentOverview.tsx) and [frontend/lib/trade/agents.ts](../../frontend/lib/trade/agents.ts). The green connectivity badge in each card is endpoint health only.

| # | Agent / dashboard | Main API prefix | Core implementation | Human gate / important limitation |
|---:|---|---|---|---|
| 1 | Supplier Discovery | `/api/v1/discovery` | guarded public/SerpApi research, extraction, dedupe, job ledger | Admin review; search/provider use is budgeted |
| 2 | Supplier Qualification | `/api/v1/qualification` | evidence/identity evaluation and optional Gemini assistance | Admin review; no automatic supplier approval |
| 3 | Supplier Catalog Intake | `/api/v1/catalog` | CSV/XLSX/PDF ingest, row validation/versioning | publication review; source-linked rows only |
| 4 | Supplier Stock Monitor | `/api/v1/stock` | policies, drafts, inbound, attachments, stock proposals | no commercial send/release without approval |
| 5 | Buyer Discovery | `/api/v1/buyer-discovery` | persisted buyer candidate research and review | schedule can be disabled; no automatic buyer approval |
| 6 | Buyer RFQ Triage | `/api/v1/buyer-rfq` | intake, file extraction, corrections, state machine | closed/rejected records excluded from active workflow |
| 7 | Buyer Intent Signals | `/api/v1/buyer-intent` | deterministic assessment, optional AI explanation | source eligibility and review required |
| 8 | Buyer Match Assistant | `/api/v1/buyer-matching` | normalized requirements, verified offers, hard constraints | `NO_VERIFIED_INVENTORY` blocks unsupported matching |
| 9 | Pricing & Margin Guard | `/api/v1/operations/pricing` | Decimal calculations, policies, evaluations, quote binding | current policy and evidence must authorize quote |
| 10 | Policy & Data Guard | `/api/v1/operations/compliance` | versioned deterministic scans/action rules/audit | blocks or demands review in mutation transactions |

### 6.1–6.10 individual operational notes

#### 1. Supplier Discovery

**Purpose and inputs.** Finds possible suppliers from approved seeds or guarded public search results. It accepts filters and manual/automated job initiation through [backend/agents/supplier_discovery/api.py](../../backend/agents/supplier_discovery/api.py). `providers.py` derives a credential fingerprint, keeps a budget/cache ledger, and uses SerpApi’s DuckDuckGo engine; `safety.py` restricts unsafe/private targets and workflow code records evidence/attempts.

**Processing and output.** A queued job gathers permitted evidence, validates fields, deduplicates by normalized company/domain, creates `discovery_leads` and `discovery_sources`, then exposes a Pending Review handoff. It records `discovery_jobs`, attempts, results, and `discovery_activity`. Search budget, robots/public-crawling safeguards, and provider account checks are explicit. API includes summary, leads, preview, jobs, cancel, provider check, schedule controls, and lead review. UI: `/console/admin/agents/supplier-discovery`.

**Scheduling/errors/tests.** The saved `discovery_schedule` controls interval and next run; source indicates a polling scheduler rather than a cloud queue. Failures are job state/error records; restart marks interrupted queued/running discovery jobs failed. Tests: [backend/tests/test_discovery.py](../../backend/tests/test_discovery.py), [backend/tests/test_automation.py](../../backend/tests/test_automation.py), and browser scripts such as `frontend/scripts/discovery-browser.mjs`. At the documented observation point, provider calls were not newly performed for this document.

#### 2. Supplier Qualification

**Purpose.** Converts reviewed supplier leads into evidence-backed evaluations and catalog eligibility. `verification.py`, `comparison.py`, `research.py`, and `workflow.py` perform identity/evidence processing; `gemini.py` and schemas offer optional structured assistance.

**Data/API/UI.** It owns `qualification_jobs`, `qualification_evidence`, AI cache/usage/control, market prices, and settings. Endpoints cover summary, supplier list, evaluation queue, job read/review, automation settings, market research/prices/compare. UI: `/console/admin/agents/supplier-qualification`.

**Safety.** Admin dependency is mandatory. A result is not a supplier approval; review records and correct supplier linkage are required. AI is optional and must not silently decide commercial eligibility. Tests: [backend/tests/test_qualification.py](../../backend/tests/test_qualification.py), `test_supplier_ecosystem.py`, Gemini schema/workload tests.

#### 3. Supplier Catalog Intake

**Purpose.** Imports authentic supplier catalog files/URLs into reviewable rows. `parsers.py` handles supported formats, `normalization.py` canonicalizes data, and `workflow.py` creates durable job stages.

**Data/API/UI.** Tables include `catalog_jobs`, `catalog_rows`, `catalog_products`, mappings, audit, controls, AI usage/cache. APIs expose summaries/options, imports/source/export, rows/edit/review, controls and publication actions. UI: `/console/admin/agents/supplier-catalog`.

**Safety.** Original file/source metadata, row ordinal, errors, warnings, and versions are retained. Publish occurs only through review; matching consumes eligibility-filtered offers rather than every row. Body-size middleware is registered in [backend/main.py](../../backend/main.py). Tests: [backend/tests/test_catalog_intake.py](../../backend/tests/test_catalog_intake.py).

#### 4. Supplier Stock Monitor

**Purpose.** Maintains monitoring policies for eligible suppliers, creates controlled outbound stock requests/drafts, ingests replies, quarantines unresolved inbound mail, extracts attachments, and proposes—not directly applies—inventory changes.

**Data/API/UI.** [backend/agents/supplier_stock_monitor/schema.sql](../../backend/agents/supplier_stock_monitor/schema.sql) defines policies, contacts, watches, requests, messages, attachments, jobs, proposals, events and append-only audit. Router groups include `/stock`, `/stock/drafts`, `/stock/email-workspace`, `/stock/workflow-console`, and `/stock-hooks/resend`. UI: `/console/admin/agents/supplier-stock` and Email Operations.

**Safety.** Contacts must be confirmed; supplier policies may exclude/opt out; inbound signature/trust and thread association protect intake. Attachment hashes and scan state are retained. Review selects approved change fields; mock/local outbox is distinct from a live authorized provider path. Tests: [backend/tests/test_stock_monitor.py](../../backend/tests/test_stock_monitor.py), `test_email_drafts.py`, `test_email_workspace.py`, `test_resend_integration.py`.

#### 5. Buyer Discovery

**Purpose.** Researches potential buyers and persists evidence-backed candidates separately from public product research. Modules `candidates.py`, `providers.py`, `jobs.py`, `scheduler.py`, and `management.py` implement discovery/review/scheduling.

**Data/API/UI.** Uses `buyer_discovery_leads`, sources, jobs, reports, activity, AI runs, and `buyer_discovery_schedule`; UI `/console/admin/agents/buyer-discovery`. APIs cover summary/leads/jobs/detail/preview/create/review and management settings, automation, activity, buyers.

**Safety.** Admin-only routes, dedupe keys, source URLs/evidence, and explicit review protect identity handoff. Historic acceptance says Innovative Biscuits and Mayfair were persisted; this is a historic report, not a fresh assertion about every current record. Tests: `test_buyer_discovery.py`, `test_buyer_candidates.py`, `test_buyer_scheduler.py`.

#### 6. Buyer RFQ Triage

**Purpose.** Receives genuine inbound requests, attachments and corrections; extracts normalized requirements into a stateful review path.

**Data/API/UI.** `buyer_rfqs`, extractions, immutable revisions, workflow, clarifications/replies/events. APIs offer create/list/detail/upload/extraction source/patch, decision/state, buyer association, clarifications and reply capture. UI `/console/admin/agents/buyer-rfq`.

**Safety.** Content hashes and unique source IDs prevent duplicates. Closed status is intentionally outside active matching. The state machine includes Received, Extracting, Needs Review, Needs Clarification, Ready for Matching, Under Review, Closed. Tests: `test_buyer_rfq_intake.py`, `test_buyer_rfq_extraction.py`, `test_rfq_review.py`.

#### 7. Buyer Intent Signals

**Purpose.** Evaluates eligible buyer/RFQ/enquiry-derived sources for actionable purchasing intent without treating public company research as confirmed demand.

**Data/API/UI.** `rules.py` is the deterministic basis; `ai.py`/`prompts.py` are optional. Jobs, assessments, reviews, source versions, changes, follow-ups, scan cursor and settings are persisted. UI `/console/admin/agents/buyer-intent`; APIs include source listing/analyze/signals/review/priority/changes/follow-ups/clarification/handoff/jobs/activity/settings.

**Safety.** Source snapshots/versions make results reproducible; missing information is recorded rather than invented. Gemini is optional and cannot replace validation/review. Tests: [backend/tests/test_buyer_intent.py](../../backend/tests/test_buyer_intent.py).

#### 8. Buyer Match Assistant

**Purpose.** Matches reviewed normalized requirements to eligible supply using material, GSM, dimensions, MOQ, quantity, delivery, currency/price basis, freshness and other hard constraints.

**Data/API/UI.** `inventory.py`, `normalization.py`, `requirements.py`, `engine.py`, `service.py` and optional `ai.py` implement the service; its database has requirements/reviews, jobs/candidates, shortlists/decisions, invalidations/events/settings. UI `/console/admin/agents/buyer-matching`.

**Safety.** It has triggers for relevant inventory/RFQ/qualification changes and immutable snapshots/decisions. A changed offer invalidates affected work. Legacy/demo or unverified catalog data is excluded; no qualifying offer yields `NO_VERIFIED_INVENTORY`. Tests: [backend/tests/test_buyer_matching.py](../../backend/tests/test_buyer_matching.py).

#### 9. Pricing & Margin Guard

**Purpose.** Performs deterministic, exact financial validation before a supported commercial quote can advance. [backend/agents/operations/pricing.py](../../backend/agents/operations/pricing.py) uses Python `Decimal`, not LLM output, to calculate:

```text
landed cost = supplier cost + freight + evidenced additional charges
gross profit = selling price − landed cost
gross margin % = gross profit / selling price × 100
markup % = gross profit / landed cost × 100
```

Division by zero, missing data, invalid/negative values, units, MOQ, stale offers, missing FX, currency mismatch, unverified inventory and low margin become deterministic findings. Multi-allocation requests validate complete approved shortlist coverage, per-line offer evidence/quantity/unit/costs/currency, and consolidate only compatible supported lines.

**Data/API/UI.** Operations tables are `ops_policy_versions`, `ops_evaluations`, `ops_decisions`, `ops_audit`. APIs include summary/history/audit, policy setup, evaluate, evaluation review, quote authorization and draft binding. UI `/console/admin/agents/ops-pricing`, with overview/evaluations/margin/exceptions/pending/history/settings tabs in [frontend/components/console/OperationsDashboard.tsx](../../frontend/components/console/OperationsDashboard.tsx).

**Safety.** An Admin policy is required; a model may explain anomalies only if later enabled and cannot invent cost or approve. `authorize` rechecks policy, approved shortlist, exact evidence and review. `bind-draft` binds pricing/compliance evidence to an immutable email draft snapshot. Tests: [backend/tests/test_operations.py](../../backend/tests/test_operations.py).

#### 10. Policy & Data Guard

**Purpose.** Applies versioned, deterministic Allow/Block/Needs Review/Warn policy outcomes to protected data and commercial actions; it is not a legal certification engine.

**Data/API/UI.** Shares Operations tables/API/UI, using `/operations/compliance` policy, scan, history/audit and evaluation review endpoints. `enforce_action` in [backend/agents/operations/api.py](../../backend/agents/operations/api.py) is invoked inside protected transactions.

**Safety.** It checks actor role, current policy version, source/operational evidence and critical states. Covered action rules include qualification, catalog publication, inventory approval, RFQ progression, matching/shortlist, pricing exception, quote authorization and outbound workflow paths described in the deployment handoff. A block/review is audited; review does not rewrite historical records or bypass underlying domain validation. Tests: `test_operations.py` and agent-specific authorization tests.

## 7. Supplier operations

```mermaid
flowchart LR
  Search[Approved public search/seeds] --> Lead[Discovery lead + evidence]
  Lead --> Q[Qualification job]
  Q -->|reviewed eligible| Import[Catalog import]
  Import --> Rows[Validated, source-linked rows]
  Rows -->|approved publish| Offer[Eligible catalog offer]
  Offer --> Watch[Stock watch/policy]
  Watch --> Draft[Approved stock-request draft]
  Draft --> Reply[Trusted supplier reply]
  Reply --> Proposal[Inventory change proposal]
  Proposal -->|human review| Offer
```

No arrow implies automatic promotion. Discovery uses controlled provider accounting and public-source protection. Qualification links evidence to the correct supplier. Catalog preserves raw/provenance data. Stock Monitor’s inbound unresolved messages remain quarantined and reply extraction creates proposed changes for review. This separation prevents a benchmark row, public product family, or demo stock record from becoming verified commercial inventory.

## 8. Buyer operations

```mermaid
flowchart LR
  Research[Buyer research] --> Buyer[Reviewed buyer identity]
  Email[Inbound mail] --> RFQ[RFQ with source/hash]
  RFQ --> Extract[Extraction + corrections]
  Extract -->|reviewed| Requirement[Normalized requirement]
  Requirement --> Intent[Intent assessment]
  Requirement --> Match[Verified offer matching]
  Intent --> Match
  Match --> Shortlist[Approved sourcing shortlist]
  Shortlist --> Price[Pricing evaluation]
  Price --> Guard[Policy/quote authorization]
```

Buyer Foundation in `backend/buyer_foundation/` supplies events, audit, contracts, provider interfaces and role permissions. Buyer workflow events/runs have idempotency keys. Existing buyer/public enquiry data is not automatically evidence of purchasing intent; RFQ or approved source eligibility is required.

## 9. Email Operations

Email Operations is an Admin workspace at `/console/admin/email-operations`, implemented by [frontend/components/console/EmailOperationsDashboard.tsx](../../frontend/components/console/EmailOperationsDashboard.tsx), the Email Workspace router, and guarded draft router.

| Section | Backend behavior |
|---|---|
| Overview | counts, readiness, provider/health summary |
| Inbox | received messages, conversations, sender/subject/body/date and attachments |
| Compose | sender, To/CC/BCC, subject/body, attachments; typed validation |
| Drafts | revisions, edits, duplicate/discard, attachments |
| Outbox | send attempt/status and reconciliation information |
| Sent | delivery/provider event history where stored |
| Quarantine & Review | untrusted/signature-unresolved inputs stay isolated until review |
| RFQ Processing | turns reviewed inbound material into RFQ processing; no automatic release |
| Settings & Health | backend-only configuration readiness and safe operational state |

### 9.1 Inbound and outbound diagrams

```mermaid
flowchart LR
  Provider[Resend inbound webhook] --> Sig[Signature/trust validation]
  Sig -->|untrusted| Q[Quarantine]
  Sig -->|trusted| M[stock_messages + hash]
  M --> A[Attachments + scan/hash]
  A --> R[Admin classify/review]
  R --> RFQ[RFQ processing or supplier workflow]
```

```mermaid
flowchart LR
  Compose[Create draft] --> Rev[Immutable revision snapshot]
  Rev --> Attach[Attachment manifest/hash]
  Attach --> Approval[Request/Admin approval]
  Approval --> Policy[Policy + exact quote binding if required]
  Policy --> Attempt[Idempotent send attempt]
  Attempt -->|accepted| Provider[Resend or configured transport]
  Attempt -->|uncertain| Reconcile[Do not blind resend; reconcile]
  Provider --> Events[Signed delivery events]
```

The webhook route is `/api/v1/stock-hooks/resend`. `stock_delivery_events` de-duplicates delivery events and `email_send_attempts` uses unique attempt keys. The documented default local launcher forces mock mode, disables inbound authorization and clears live send authorization. Do not expose `RESEND_API_KEY`, webhook secret, attachment bytes, recipient data, or session tokens in documentation or frontend bundles.

## 10. Operations guards

Pricing and Policy/Data Guard are intentionally local typed FastAPI components, not a new independent AI service. They reuse existing Admin authentication, SQLite transactions, audit records, buyer shortlist eligibility, email draft snapshots and the optional Gemini boundary. Existing Operations technical design says OPA is not added and Gemini is disabled for Operations; current policy decisions remain deterministic.

Quote binding captures the pricing evaluation identity/fingerprint, current compliance policy, draft ID/revision, recipients/content/attachment-derived snapshot hash. Any material draft change invalidates the approval/binding. On submission, draft validation rechecks authorization; ambiguous transport state remains reconciliation work rather than a blind resend.

## 11. Extraction and matching

Catalog and RFQ parsing support CSV/XLSX/PDF, with RFQ/stock workflows also carrying attachment metadata and validation. Exact support for every public-site advertised image/document format is **not verified** from backend parsing source; public form acceptance is broader than the confirmed parser list. `defusedxml` and file/body limits are defenses, not a substitute for malware scanning infrastructure.

Normalization produces typed fields and errors/warnings; original row/source references remain. RapidFuzz is a declared dependency and is used for matching-related fuzzy comparisons. Optional Gemini paths are controlled by settings/usage records. No ChromaDB, BGE model, separate vector database, or repository-integrated OPA service was found in the audited files.

## 12. Database

### 12.1 Ownership and key table groups

| Owner | Tables (representative; all are application-owned SQLite tables) |
|---|---|
| Identity/legacy trade | `users`, `sessions`, `login_attempts`, `vendors`, `buyers`, `contacts`, `items`, `uploads`, `enquiries`, `settings`, `origins`, `freight_lanes`, `sendouts`, `sendout_messages` |
| Supplier Discovery | `discovery_*` tables: leads, sources, jobs, schedule, activity, attempts, search results, provider check |
| Qualification | `qualification_jobs`, evidence/prices/settings, AI cache/controls/usage |
| Catalog | `catalog_jobs`, rows, products, mappings, controls, audit, AI cache/usage |
| Stock and mail | `stock_*`, `email_drafts`, revisions, recipients, attachments/bytes, approvals/audit, send attempts, message state, email RFQ processing |
| Buyer foundation/discovery | `buyer_workflow_events`, runs, audit; `buyer_discovery_*`; `buyers`, `contacts` |
| RFQ/intent/matching | `buyer_rfqs`, extraction/revision/workflow/clarification/reply/events; `buyer_intent_*`; `buyer_match_*` |
| Operations | `ops_policy_versions`, `ops_evaluations`, `ops_decisions`, `ops_audit` |

The current database schema contains 100 application tables (read-only audit count). See per-agent `schema.sql` files and the live schema rather than treating this grouping as a full column-level DDL substitute. Important integrity design includes primary/unique keys, FK references, immutable decision/revision triggers, unique source/content hashes, active-job partial indexes, and append-only audit triggers (for example `stock_audit`).

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : authenticates
  VENDORS ||--o{ DISCOVERY_LEADS : linked_by_review
  VENDORS ||--o{ CATALOG_PRODUCTS : owns
  CATALOG_JOBS ||--o{ CATALOG_ROWS : extracts
  BUYERS ||--o{ BUYER_RFQS : associated
  BUYER_RFQS ||--o{ BUYER_RFQ_EXTRACTIONS : contains
  BUYER_MATCH_REQUIREMENTS ||--o{ BUYER_MATCH_JOBS : drives
  BUYER_MATCH_JOBS ||--o{ BUYER_MATCH_CANDIDATES : produces
  BUYER_MATCH_JOBS ||--o{ BUYER_MATCH_SHORTLISTS : proposes
  EMAIL_DRAFTS ||--o{ EMAIL_DRAFT_REVISIONS : versions
  EMAIL_DRAFTS ||--o{ EMAIL_APPROVALS : approves
  OPS_POLICY_VERSIONS ||--o{ OPS_EVALUATIONS : governs
  OPS_EVALUATIONS ||--o| OPS_DECISIONS : reviewed_by
```

### 12.2 Migration, backup, and retention

Startup calls each agent migration function. [backend/migrate_sqlite.py](../../backend/migrate_sqlite.py) creates a timestamped SQLite backup, uses `BEGIN IMMEDIATE`, checks pre/post counts, foreign keys, and `PRAGMA integrity_check`, and restores its backup if verification fails. It is additive for its supported schema and legacy enquiry import. Do not use it as permission to reset an existing database.

For a WAL-consistent backup, use SQLite’s backup API or `VACUUM INTO`/online backup while coordinating writes; do not copy only `trade.db` while ignoring active WAL state. Use [scripts/verify-business-integrity.py](../../scripts/verify-business-integrity.py) to snapshot/compare records and hashes before/after a change. On PostgreSQL migration, retain UUID/text identifiers, JSON payload semantics, unique idempotency keys, immutable audit constraints, Decimal strings/NUMERIC precision, and replace SQLite immediate write exclusion with transactional row locks or serializable transactions.

## 13. API reference

All agent APIs are FastAPI routes under `/api/v1`; most require `cp_session` and Admin role. Request/response body models are in the corresponding `api.py`, `models.py`, or operations pricing module; use FastAPI OpenAPI at `/openapi.json` on an authorized local environment for exact generated schemas. Representative values below are fictional.

| Group | High-level routes | Permission / common outcomes |
|---|---|---|
| Runtime | `GET /health`, `GET /runtime/email-operations`, `GET /api/v1/agents` | health metadata; not a business-action authorization proof |
| Discovery | `GET /summary`, leads/jobs/detail; `POST /jobs/preview`, `/jobs`, cancel, provider check, schedule, review | Admin; 401/403/409/422 |
| Qualification | summary/suppliers/jobs/prices; evaluate/review/automation/market actions | Admin |
| Catalog | summary/options/imports/rows/products/export; import/url/control/edit/review/action | Admin; multipart/source checks |
| Stock | summary/options/suppliers/inventory/requests/messages/proposals/followups/activity; policies, contacts, actions, attachments, process, tick | Admin |
| Email | `/stock/drafts/*`, `/stock/email-workspace/*`, `/stock-hooks/resend` | Admin for workspace/drafts; webhook uses signature path rather than browser session |
| Buyer discovery | summary/leads/jobs/detail/preview/create/review/settings/automation/activity/buyers | Admin |
| RFQ | settings/options/summary/rfqs/extractions/decisions/state/buyer/clarifications | Admin |
| Intent | summary/sources/signals/opportunities/jobs/activity/settings; analyze/review/priority/followups/retry | authenticated authorized user dependency |
| Matching | summary/sources/requirements/jobs/inventory/shortlists/activity/settings; import/review/run/retry/clarify | authorized buyer user scope |
| Operations | `GET /{pricing|compliance}/summary|history|audit`; policy/evaluate/authorize/bind/scan/review | Admin; transaction/policy failures commonly 409 |

Example pricing payload shape (illustrative only):

```json
{
  "catalog_id": 123,
  "quantity": "1000",
  "unit": "piece",
  "selling_price": "2.50",
  "currency": "USD",
  "freight": "120.00",
  "additional_costs": [{"name": "inspection", "amount": "25.00", "evidence": "attachment:example"}]
}
```

Invalid Pydantic types/fields produce HTTP 422; missing credentials/policy/evidence are domain failures and should be returned visibly, not converted to empty results. The frontend proxy route inventory is in `frontend/app/api/console/` and routes requests to the corresponding backend prefix.

## 14. Security and authorization

* Agent routers verify `cp_session`, active user, and role on the backend. Discovery’s Admin dependency additionally checks browser origin for non-GET requests.
* Admin is required for supplier decisions, catalog publication, policies, operations reviews, email drafts/approvals, and stock mutations. Buyer intent/matching use their shared user/permission scope.
* Credentials are read only on the server from environment/backend `.env`; do not put provider credentials in `NEXT_PUBLIC_*` variables.
* Webhook validation, quarantine, sender/thread association, attachment hashes and duplicate keys protect inbound email processing.
* Email draft revisions, approval content hashes and send-attempt idempotency protect outbound changes/retries.
* SQLite audit/decision triggers protect selected histories from modification; application transactions and policy evaluation protect current state.
* CORS in [backend/main.py](../../backend/main.py) currently allows local `localhost:3000` origins and only `GET` at middleware level. Deployment requires deliberate reverse-proxy/CORS review; do not infer a public production posture from local configuration.

Known limitations: no complete externally audited authorization/security assessment is in the repository; malware scanning implementation is not established by the dependency list; legal/privacy certification is not evidence-backed; a local SQLite file is not a multi-node production datastore.

## 15. Local development

### 15.1 Prerequisites

Use Git, Node.js compatible with Next 16, Python compatible with the pinned backend dependencies, and Windows PowerShell for the maintained launcher. Exact version check on the target machine is required. Do not copy a canonical commercial database or secrets onto an untrusted machine.

```powershell
git clone <approved-repository-url>
cd cardboard-trade

# Create/activate a private backend environment as appropriate for your Python install.
py -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt -r backend\requirements-dev.txt

cd frontend
npm ci
cd ..
```

Create `backend/.env` from `backend/.env.example`, populate only authorized local configuration, and point both processes at a **new disposable or approved local** `TRADE_DATA_DIR`. Do not overwrite `frontend/data/trade.db`. Existing environment names are documented in section 16.

### 15.2 Start safely

For audit/review, use recovery mode so workers do not start:

```powershell
.\start-local.ps1 -RecoveryMode
```

The launcher verifies a shared database fingerprint and API contract, forces stock email mock mode/inbound disabled/live-send authorization empty, and starts Next on `127.0.0.1:3000`. It starts FastAPI only when port 8000 is unavailable; it reuses a healthy matching backend without restarting its scheduler. Normal mode is deliberately an operational decision:

```powershell
.\start-local.ps1
```

Alternative foreground backend:

```powershell
$env:TRADE_DATA_DIR = 'D:\safe-local-data'
$env:CARDBOARD_RECOVERY_MODE = '1'
backend\.venv\Scripts\python.exe backend\run.py
```

Then open `http://localhost:3000`, sign in with locally provisioned accounts, and check `http://127.0.0.1:8000/health`. Never publish default README credentials beyond an isolated local seed environment; change them before any non-local use.

### 15.3 Checks

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q

cd ..\frontend
node node_modules\typescript\bin\tsc --noEmit --incremental false
npm run lint
npm run build
```

If port 3000 is occupied, stop only the identified local frontend through normal controls; if port 8000 is occupied, confirm it is the intended backend/database via `/health` before stopping anything. Never delete databases to solve a port or schema problem.

## 16. External providers

| Provider/integration | Purpose | Configuration names/evidence | Operational rule |
|---|---|---|---|
| SerpApi / DuckDuckGo | supplier search | `SERPAPI_API_KEY`, discovery provider/source/budget variables | credential stays backend-only; account/budget checks protect paid use |
| Crawlee | controlled public crawling | declared backend dependency; source policy/allowed domains/seeds | respect public-source/robots/network safeguards; no unsanctioned crawl |
| Gemini | optional structured assistance | `GEMINI_*` configuration, existing adapter/usage controls | disabled/unavailable mode must work; never decides approval/cost |
| Resend | outbound/inbound email path | `RESEND_API_KEY`, sender/domain and webhook configuration | credentials server-only; live send and webhook verification require separate authorization |
| ngrok | local webhook exposure | no verified mandatory implementation/config found | optional operational tunnel, not a production security boundary |
| SMTP/Nodemailer | legacy frontend sendout path | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_SECURE`, `MAIL_FROM` in README | default local demo is outbox, not live delivery |

For Resend: verify domain and sender ownership in the provider account, configure the inbound webhook URL over HTTPS, protect the signing secret in backend environment, and confirm endpoint/signature behavior with controlled provider fixtures before enabling live delivery. This repository does not prove current external DNS/domain/provider acceptance; mark it **Not verified** until an authorized operator verifies it.

## 17. Testing and QA

### 17.1 Available test inventory

Backend pytest modules cover discovery, automation, qualification, catalog, stock/email drafts/workspace/Resend, buyer foundation/discovery/RFQ/intent/matching, Operations, agent registry and Gemini schemas/workloads. Browser scripts under `frontend/scripts/` cover agent pages, supplier/buyer flows, recovery/persistence, email/RFQ workspace, regression smoke, provider mocks, and build acceptance.

| Agent | Primary backend test evidence | Browser/fixture evidence |
|---|---|---|
| Discovery | `test_discovery.py`, `test_automation.py` | `discovery-browser.mjs`, `automation-48h-browser.mjs` |
| Qualification | `test_qualification.py`, `test_supplier_ecosystem.py` | `qualification-browser.mjs` |
| Catalog | `test_catalog_intake.py` | `catalog-browser.mjs` |
| Stock/email | `test_stock_monitor.py`, email/Resend tests | `stock-browser.mjs`, `resend-browser.mjs` |
| Buyer discovery | `test_buyer_discovery.py`, candidates/scheduler | buyer acceptance scripts |
| RFQ | intake/extraction/review tests | RFQ acceptance scripts |
| Intent | `test_buyer_intent.py` | intent browser/restart scripts |
| Matching | `test_buyer_matching.py` | match browser/normal scripts |
| Pricing/compliance | `test_operations.py` | operations/handoff acceptance scripts |

Historic handoff [deliverables/deployment/TEN_AGENT_ACCEPTANCE.md](../../deliverables/deployment/TEN_AGENT_ACCEPTANCE.md) records **402 passed** for a 2026-11-23 backend run and successful TypeScript/ESLint/build. It is historic evidence, **not a claim that the current tree was fully retested by this documentation-only task**. The immediately preceding UI-only card work recorded successful TypeScript, ESLint, production build, and Playwright Live/Offline badge checks; it did not rerun the full suite.

### 17.2 Safe testing rule

Use disposable databases/mocked providers for destructive, provider, attachment, send, scheduler, and retry tests. Snapshot the canonical DB first; do not call live paid search/Gemini/email while documenting or running ordinary regression checks. Browser acceptance should verify rendered behavior and controlled errors, not merely HTTP 200.

## 18. Schedulers, recovery, and operations

`backend/main.py` migrates first. In normal mode it recovers RFQ/intent/matching/stock/catalog state and starts buyer matching/intent workers, buyer discovery scheduler registration, stock/catalog workers, supplier discovery scheduler, and qualification worker. It cancels tasks during shutdown. In recovery mode it yields after migrations and starts none of them.

Supplier Discovery’s schedule is stored in `discovery_schedule`; Buyer Discovery’s is in `buyer_discovery_schedule`. Their enabled flag, saved interval, next run and worker runtime are separate facts. A health response can show a backend live while the agent is paused; a scheduler can be enabled while no worker is running in recovery mode. **Backend Live ≠ Agent Running ≠ Schedule Enabled.**

For recovery: back up the DB/WAL consistently, capture integrity and fingerprints, start with `-RecoveryMode`, inspect jobs/errors/audits, correct code/configuration on a copy, then obtain explicit operational approval before normal worker restart. Do not reset queued/historical records merely to make a dashboard look clean.

## 19. Deployment and readiness

Read [deliverables/deployment/DEPLOYMENT_HANDOFF.md](../../deliverables/deployment/DEPLOYMENT_HANDOFF.md), [DATABASE_AND_MIGRATIONS.md](../../deliverables/deployment/DATABASE_AND_MIGRATIONS.md), [EXTERNAL_PROVIDERS.md](../../deliverables/deployment/EXTERNAL_PROVIDERS.md), [WORKERS_AND_SCHEDULERS.md](../../deliverables/deployment/WORKERS_AND_SCHEDULERS.md), [SECURITY_AND_OPERATIONS.md](../../deliverables/deployment/SECURITY_AND_OPERATIONS.md), and [RELEASE_READINESS.md](../../deliverables/deployment/RELEASE_READINESS.md) alongside this document. They are deployment-era evidence and must be reconciled with source/current environment before release.

Production requires at least: managed secrets; separated environments; HTTPS/reverse proxy; durable private attachment storage; backed-up/monitored database; signed webhook endpoint; provider domain verification; logging/alerts; worker coordination; least-privilege roles; real retention/privacy review; controlled migrations; and a supported SQLite-to-PostgreSQL or other multi-user database plan. Localhost functionality and fixtures do not establish production readiness or unsupervised external operations.

## 20. Troubleshooting

| Symptom | Safe diagnosis and resolution |
|---|---|
| Port 3000 used | Identify the listener; stop only the intended frontend through its normal process controls. |
| Port 8000 used | Request `/health`, verify service/database fingerprint, then decide whether to reuse it. |
| API 401/403 | Verify active session, user role, cookie forwarding, backend database identity; do not disable dependencies. |
| API 422 | Inspect FastAPI response `detail`, route method/query/body and Pydantic model; correct client payload rather than suppress validation. |
| SQLite locked | Stop competing write processes in a planned maintenance window; inspect WAL/processes; never delete DB/WAL files. |
| Resend unavailable | Check backend-only `RESEND_API_KEY`, sender/domain verification, webhook signing config, mock/live gate; do not place a key in the browser. |
| Sender unauthorized | Verify provider domain/sender in the provider account; preserve draft and error history. |
| Webhook/quarantine | Verify signature/raw body/path; leave message quarantined until authorized review. |
| Parse failure | Inspect original attachment metadata, parser error and validation warnings; create correction/review rather than fabricating fields. |
| Agent card Offline | Confirm the corresponding `/api/console/.../summary` proxy/backend route and authentication. Live is connectivity only. |
| Recovery status | Check `CARDBOARD_RECOVERY_MODE`, `/health`, persisted schedule and task state separately. |
| No matches | Check reviewed requirement and eligible verified inventory; preserve `NO_VERIFIED_INVENTORY` if prerequisites fail. |

## 21. User guides

### Website visitor

Browse products and export positioning, choose buying/selling/general request, provide company/contact/requirement information, attach allowed supporting material, and retain the returned reference. A submission requests human follow-up; it is not a confirmed quote or contract.

### Admin

Use Control Center to navigate the ten agents. Review evidence and errors before decisions. Use settings only with authority; do not infer operational activity from Live. In Email Operations, review inbound trust/quarantine, compose/revise drafts, attach files, request approval, and release only after all indicated gates have passed.

### Supplier operator

Review discovery candidates and sources, request qualification, assess evidence, ingest source-backed catalog files, correct rows with evidence, approve only valid publications, and use stock-monitor policies/contacts only for permitted suppliers. Review proposals field-by-field.

### Buyer operator

Review buyer candidates and RFQs, correct extraction with provenance, move only eligible RFQs to matching, inspect hard-constraint explanations, and approve/reject shortlists with reasons. Do not turn public research into a purchasing commitment.

### Developer and system operator

Use a disposable DB for mutations; run the checks in section 15; take a WAL-consistent backup and integrity snapshot before migrations; use recovery mode to inspect state; preserve audit/job histories; and update the deployment handoffs when verified behavior changes.

## 22. Capability matrix and roadmap

| Feature | Implemented | Tested evidence | Enabled/live verified | Limitations |
|---|---:|---:|---:|---|
| Public marketing/enquiry site | Yes | component/source audit | local UI only | marketing claims marked `CONFIRM` need business validation |
| Supplier discovery | Yes | discovery/automation tests | provider execution not run for this document | paid search/configuration requires authorization |
| Qualification | Yes | qualification/Gemini fixture tests | no new Gemini call | human decision required |
| Catalog intake | Yes | catalog tests | no publication performed | source and review required |
| Stock monitoring/email | Yes | stock/email/Resend mock tests | live provider not verified | mock/local gates by default |
| Buyer discovery | Yes | buyer tests | schedule state environment-dependent | review required |
| RFQ/intents/matching | Yes | buyer fixture tests | no genuine new RFQ/match asserted | verified inventory prerequisite |
| Pricing/Policy guards | Yes | Operations tests/handoff | policies/evidence environment-dependent | no AI approval; policy must be configured |
| Exact commercial email binding | Yes | historic operations/email handoff | no live send asserted | generic draft classification noted open in handoff |
| Production deployment | Partially | docs/scripts | No | providers, storage, monitoring, security and staging prerequisites remain |

Recommended next milestones: repeat full test suite in a clean disposable environment; reconcile historic handoffs against the current branch; establish a staging environment with external secrets/domain/webhook controls; conduct security and retention review; formalize PostgreSQL migration/worker coordination; and execute authorized, evidence-backed provider acceptance. These are recommendations, not claims of completed work.

## 23. Glossary and appendices

| Term | Meaning |
|---|---|
| RFQ | Request for quotation; an inbound buyer requirement, not automatically approved demand. |
| MOQ | Minimum order quantity. |
| GSM | Grams per square metre, a packaging material property. |
| FOB/CFR/EXW | Trade price/delivery bases; exact applicability is quote-specific. |
| Provenance | Origin/source evidence, version and linkage supporting a data value. |
| Idempotency | Repeated same request has one intended business effect. |
| Quarantine | Isolated inbound material that may not progress until review. |
| Correlation ID | Durable identifier relating policy/evaluation/audit events. |
| Source snapshot | Stored normalized input used to reproduce a decision. |

### Environment variable reference (names only)

`TRADE_DATA_DIR`, `AGENTS_API_URL`, `CARDBOARD_RECOVERY_MODE`, `STOCK_EMAIL_MODE`, `STOCK_INBOUND_AUTHORIZED`, `STOCK_LIVE_SEND_AUTHORIZATION`, `SERPAPI_API_KEY`, `DISCOVERY_SEED_URLS`, `DISCOVERY_ALLOWED_DOMAINS`, `DISCOVERY_SOURCE_POLICY`, `DISCOVERY_SCHEDULE_SECONDS`, `DISCOVERY_MONTHLY_SEARCH_LIMIT`, `DISCOVERY_RESERVED_SEARCHES`, `GEMINI_MODEL`, `GEMINI_API_VERSION`, `RESEND_API_KEY`, SMTP variables described in README, and proxy variables defined in `frontend/app/api/console/`. Read [backend/.env.example](../../backend/.env.example) and [frontend/.env.example](../../frontend/.env.example) for the complete repository-maintained list; never add values to documentation.

### Important references

* [README.md](../../README.md), [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md), [VISION.md](VISION.md)
* [backend/main.py](../../backend/main.py), [backend/migrate_sqlite.py](../../backend/migrate_sqlite.py), [start-local.ps1](../../start-local.ps1)
* [backend/agents](../../backend/agents), [backend/tests](../../backend/tests), [frontend/scripts](../../frontend/scripts)
* [deliverables/deployment](../../deliverables/deployment)
* [scripts/verify-business-integrity.py](../../scripts/verify-business-integrity.py)

### Full table inventory

The following inventory is derived from a read-only `sqlite_master` inspection of the canonical schema. It lists names only, so it does not disclose business data. Column responsibilities and constraints are defined in the linked agent schema files and summarized in section 12.

| Domain | Tables |
|---|---|
| Core identity/trading | `users`, `sessions`, `login_attempts`, `settings`, `vendors`, `buyers`, `contacts`, `items`, `uploads`, `enquiries`, `origins`, `freight_lanes`, `sendouts`, `sendout_messages` |
| Supplier discovery | `discovery_activity`, `discovery_attempts`, `discovery_jobs`, `discovery_leads`, `discovery_provider_check`, `discovery_schedule`, `discovery_search_results`, `discovery_sources` |
| Qualification | `qualification_ai_cache`, `qualification_ai_controls`, `qualification_ai_usage`, `qualification_evidence`, `qualification_jobs`, `qualification_prices`, `qualification_settings` |
| Catalog | `catalog_ai_cache`, `catalog_ai_usage`, `catalog_audit`, `catalog_controls`, `catalog_jobs`, `catalog_mappings`, `catalog_products`, `catalog_rows` |
| Supplier stock | `stock_ai_cache`, `stock_ai_usage`, `stock_attachments`, `stock_audit`, `stock_contacts`, `stock_delivery_events`, `stock_events`, `stock_jobs`, `stock_messages`, `stock_policies`, `stock_proposals`, `stock_requests`, `stock_settings`, `stock_watch` |
| Email workspace | `email_approval_audit`, `email_approvals`, `email_draft_attachment_bytes`, `email_draft_attachments`, `email_draft_recipients`, `email_draft_revisions`, `email_drafts`, `email_message_state`, `email_rfq_processing`, `email_send_attempts` |
| Buyer foundation/discovery | `buyer_audit_log`, `buyer_events`, `buyer_workflow_events`, `buyer_workflow_runs`, `buyer_discovery_activity`, `buyer_discovery_ai_runs`, `buyer_discovery_job_reports`, `buyer_discovery_jobs`, `buyer_discovery_leads`, `buyer_discovery_schedule`, `buyer_discovery_sources` |
| RFQ | `buyer_rfqs`, `buyer_rfq_clarifications`, `buyer_rfq_events`, `buyer_rfq_extractions`, `buyer_rfq_replies`, `buyer_rfq_revisions`, `buyer_rfq_workflow` |
| Intent | `buyer_intent_assessments`, `buyer_intent_changes`, `buyer_intent_followups`, `buyer_intent_jobs`, `buyer_intent_reviews`, `buyer_intent_scan_cursor`, `buyer_intent_settings`, `buyer_intent_source_versions` |
| Matching | `buyer_match_candidates`, `buyer_match_decisions`, `buyer_match_events`, `buyer_match_invalidations`, `buyer_match_jobs`, `buyer_match_requirement_reviews`, `buyer_match_requirements`, `buyer_match_settings`, `buyer_match_shortlists` |
| Operations | `ops_audit`, `ops_decisions`, `ops_evaluations`, `ops_policy_versions` |

### Route inventory

Paths below are concatenations of each router prefix and decorator path, extracted from FastAPI declarations. `GET` endpoints read summaries/history/source material; `POST`/`PATCH` endpoints validate typed input and require their documented authorization. Paths with `{id}`/`{identity}` are parameterized.

| Source/router | Methods and paths |
|---|---|
| App | `GET /health`; `GET /runtime/email-operations`; `GET /api/v1/agents` |
| Discovery | `GET /api/v1/discovery/public-evidence`, `/summary`, `/leads`, `/leads/{lead_id}`, `/jobs`, `/jobs/{job_id}`; `POST /jobs/preview`, `/jobs`, `/jobs/{job_id}/cancel`, `/provider/check`, `/schedule`, `/schedule/pause`, `/schedule/resume`, `/leads/{lead_id}/review` |
| Qualification | `GET /api/v1/qualification/summary`, `/suppliers`, `/jobs`, `/jobs/{job_id}`, `/market/prices`; `POST /suppliers/{lead_id}/evaluate`, `/jobs/{job_id}/review`, `/automation`, `/market/research`, `/market/prices`, `/market/compare` |
| Catalog | `GET /api/v1/catalog/summary`, `/options`, `/imports`, `/imports/{job_id}`, `/imports/{job_id}/source`, `/rows`, `/products`, `/export`; `POST /imports`, `/url`, `/controls`, `/imports/{job_id}/action`, `/rows/{row_id}/edit`, `/imports/{job_id}/review` |
| Stock Monitor | `GET /api/v1/stock/options`, `/summary`, `/email-overview`, `/suppliers`, `/inventory`, `/requests`, `/messages`, `/messages/{message_id}`, `/messages/{message_id}/outbox`, `/attachments/{attachment_id}`, `/proposals`, `/followups`, `/activity`; `POST /suppliers/{vendor_id}/policy`, `/suppliers/{vendor_id}/contacts`, `/inventory/{watch_id}/policy`, `/requests`, `/requests/{request_id}/action`, `/messages/{message_id}/review`, `/inbound/simulate`, `/messages/{message_id}/release`, `/messages/{message_id}/attachments`, `/messages/{message_id}/attachments/retrieve`, `/messages/{message_id}/process`, `/proposals/{proposal_id}/review`, `/tick`, `/settings`, `/retention` |
| Draft API | `GET /api/v1/stock/drafts`, `/{identity}`, `/{identity}/revisions`, `/{identity}/attachments/{attachment_id}`, `/{identity}/approvals`, `/outbox/list`; `POST /`, `/{identity}`, `/{identity}/discard`, `/{identity}/duplicate`, `/{identity}/attachments`, `/{identity}/attachments/{attachment_id}/remove`, `/{identity}/approvals` |
| Email Workspace | `GET /api/v1/stock/email-workspace/overview`, `/messages`, `/messages/{message_id}`, `/rfqs`; `POST /messages/reconcile`, `/messages/{message_id}/read`, `/messages/{message_id}/classify`, `/messages/{message_id}/draft`, `/messages/{message_id}/rfq`, `/rfqs/{rfq_id}/reply-draft`; webhook `POST /api/v1/stock-hooks/resend` |
| Buyer Discovery | `GET /api/v1/buyer-discovery/summary`, `/leads`, `/jobs`, `/leads/{lead_id}`, `/settings`, `/activity`, `/buyers`; `POST /preview`, `/jobs`, `/leads/{lead_id}/review`, `/settings`, `/automation/{action}` |
| Buyer RFQ | `GET /api/v1/buyer-rfq/settings`, `/options`, `/summary`, `/rfqs`, `/rfqs/{rfq_id}`, `/rfqs/{rfq_id}/extractions/{extraction_id}/source`; `POST /rfqs`, `/rfqs/{rfq_id}/upload`, `/rfqs/{rfq_id}/decision`, `/rfqs/{rfq_id}/state`, `/rfqs/{rfq_id}/buyer`, `/rfqs/{rfq_id}/clarifications`, `/rfqs/{rfq_id}/clarifications/{cid}/{action}`, `/rfqs/{rfq_id}/clarifications/{cid}/reply/capture`; `PATCH /rfqs/{rfq_id}/extractions/{extraction_id}` |
| Buyer Intent | `GET /api/v1/buyer-intent/summary`, `/sources`, `/signals`, `/opportunities`, `/signals/{id}`, `/changes`, `/followups`, `/signals/{id}/handoff`, `/jobs`, `/activity`, `/settings`; `POST /analyze`, `/signals/{id}/review`, `/signals/{id}/priority`, `/followups/{id}`, `/signals/{id}/clarification`, `/jobs/{id}/retry`, `/settings` |
| Buyer Matching | `GET /api/v1/buyer-matching/summary`, `/sources`, `/requirements`, `/jobs`, `/jobs/{id}`, `/inventory`, `/shortlists`, `/activity`, `/settings`; `POST /requirements/import`, `/requirements/manual`, `/requirements/{id}/review`, `/run`, `/jobs/{id}/retry`, `/candidates/{id}/review`, `/jobs/{id}/clarification`, `/shortlists`, `/shortlists/{id}/review`, `/settings` |
| Operations | `GET /api/v1/operations/{agent}/summary`, `/{agent}/history`, `/{agent}/audit`; `POST /pricing/policy`, `/compliance/policy`, `/pricing/evaluate`, `/pricing/evaluations/{evaluation_id}/authorize`, `/pricing/evaluations/{evaluation_id}/bind-draft`, `/compliance/scan`, `/{agent}/evaluations/{evaluation_id}/review` |
| Legacy protected adapters | `POST /api/v1/operations/legacy/users`, `/legacy/users/{identity}`, `/legacy/vendors/{identity}`, `/legacy/pricing`, `/legacy/freight`, `/legacy/buyers/{identity}`, `/legacy/buyers/{buyer_id}/contacts`, `/legacy/buyers/{buyer_id}/contacts/{identity}`, `/legacy/vendors`, `/legacy/buyers`, `/legacy/buyers/{identity}/activity` |

### Final audit limitations

This document was produced without running providers, schedulers, live email, database migrations, or mutating acceptance flows. It does not disclose secrets, database records, attachment contents, personal data, or session tokens. Current external provider/domain/DNS status, actual commercial inventory availability, legal compliance, and production readiness remain **Not verified** unless separately evidenced and authorized.
