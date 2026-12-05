# Cardboard Trade — As-Built System Design

> Code-verified snapshot of the repository on 2026-11-29. This document describes what is implemented in the current working tree, including gated and incomplete behavior. It does not describe the preferred future architecture.

## 1. Purpose and evidence

This system supports a Lahore-based cardboard-packaging export trader. It collects supplier evidence, qualifies suppliers, imports catalogs, monitors stock, discovers buyers, processes RFQs and intent, matches requirements to offers, and prepares governed quotations and communications.

The design below was cross-checked against these implementation entry points:

- `backend/main.py`, `backend/run.py`
- `backend/agents/*/api.py`, workflows, services, storage modules, and SQL schemas
- `backend/buyer_foundation/`
- `frontend/app/`, `frontend/app/api/console/`, and `frontend/lib/trade/`
- `start-local.ps1`, package manifests, tests, and module READMEs

This is a static code audit. “Implemented” below means code-wired in the current tree; it does not claim that live providers or the entire current dirty working tree were executed successfully on 2026-11-29.

Status terminology:

| Label | Meaning |
|---|---|
| Implemented | A code path, persistence, and route/UI exist locally |
| Gated | Implemented, but live provider use requires configuration or explicit authorization |
| Partial | Useful implementation exists, but an important production concern remains |
| Legacy | Still callable, but not the governed primary path |
| Scaffold | Types, mocks, or abstractions that are not the active workflow |

## 2. System context

```mermaid
flowchart LR
    public[Public visitor]
    supplier[Supplier contact]
    buyer[International buyer]
    sales[Sales user]
    admin[Admin user]

    subgraph boundary[Cardboard Trade system]
        web[Next.js public site<br/>and operations console<br/>port 3000]
        api[FastAPI backend<br/>agent APIs<br/>port 8000]
        workers[Workers and schedulers<br/>single backend process]
        db[(Shared SQLite<br/>trade.db)]
        files[(Local persistent files<br/>uploads, evidence, attachments, outbox)]
    end

    search[SerpApi / DuckDuckGo]
    searx[Optional SearXNG]
    sites[Public supplier and buyer sites]
    gemini[Google Gemini]
    resend[Resend email and webhook]
    clam[Optional ClamAV]

    public -->|browse and submit request| web
    supplier -->|onboarding, portal, email reply| web
    buyer -->|enquiry, RFQ, email reply| web
    sales -->|authenticated console| web
    admin -->|review and approval| web
    web -->|same-origin proxy with cp_session| api
    web <-->|direct server-side SQL| db
    web <-->|file operations| files
    api <-->|SQL transactions| db
    api <-->|file operations| files
    api --> workers
    workers --> db
    workers --> search
    workers --> searx
    workers --> sites
    workers --> gemini
    api <--> resend
    api --> clam
```

The central coupling is one physical SQLite database shared by Next.js through `better-sqlite3` and FastAPI through Python `sqlite3`. Both processes must resolve `TRADE_DATA_DIR` to the same directory. Selected responses expose an `X-Trade-Database` fingerprint to detect mismatches.

## 3. Runtime containers

```mermaid
flowchart TB
    browser[Browser]

    subgraph next[Next.js process]
        pages[App Router pages]
        publicApi[Public request API]
        proxies[Console API proxies]
        trade[lib/trade server modules]
        auth[Authentication and sessions]
        legacy[Legacy pricing, matching,<br/>sendouts and local EML]
    end

    subgraph fastapi[FastAPI process]
        middleware[Cookie guards, CORS,<br/>body limits, DB fingerprint]
        routers[Agent routers]
        lifecycle[Lifespan migrations<br/>and recovery]
        loops[Polling workers<br/>and schedulers]
    end

    sqlite[(frontend/data/trade.db<br/>WAL and foreign keys)]
    storage[(frontend/data and configured<br/>persistent file directories)]

    browser --> pages
    pages --> publicApi
    pages --> proxies
    pages --> trade
    publicApi --> trade
    proxies --> middleware
    middleware --> routers
    lifecycle --> sqlite
    lifecycle --> loops
    trade --> auth
    trade --> legacy
    trade <--> sqlite
    routers <--> sqlite
    loops <--> sqlite
    trade <--> storage
    routers <--> storage
```

There is no external message broker. Work is coordinated through persisted job rows, short SQLite transactions, polling loops, route background tasks, unique keys, and workflow-specific recovery logic. The current deployment assumption is one coordinating FastAPI process.

## 4. Implemented domain modules

| Module | Current responsibility | Execution | Status and boundary |
|---|---|---|---|
| Supplier Portal (Trade Ops API selector) | Onboarding, supplier accounts, uploads and admin review | Request-driven | Implemented on the shared host under `supplier_portal` |
| Supplier Discovery | Search/crawl public sources, extract evidence, deduplicate leads, schedule research | Route background work plus 5-second scheduler | Implemented; live search is provider/budget/policy gated |
| Supplier Qualification | Research and evaluate suppliers; market-price comparisons; AI usage records | Database-backed worker | Implemented; Gemini and paid analysis gated |
| Supplier Catalog Intake | Parse files/URLs, normalize rows, review, publish versioned offers | Database-backed worker | Implemented; publication requires review |
| Supplier Stock Monitor | Watches, freshness, contacts, requests/replies, proposals, drafts, inbound email | Database-backed worker plus request work | Implemented; live email and inbound processing gated |
| Buyer Discovery | Search/crawl and score potential buyers, review and link canonical buyers | Route background task plus scheduler | Implemented; live, AI, and schedule separately gated |
| Buyer RFQ | Create RFQs, upload/extract files, revise, clarify, decide and link buyers | Mostly request-triggered | Implemented; overlaps with email RFQ adapter |
| Buyer Intent | Version sources, detect/score signals, review priorities and follow-ups | Database-backed worker | Implemented; optional AI gated |
| Buyer Matching | Normalize requirements, score versioned offers, allocate, shortlist and invalidate | Worker plus route background dispatch | Implemented; reservations/external quotes excluded |
| Operations | Pricing/margin evaluation, policy/compliance evaluation, authorization and audit | Synchronous API | Implemented; unmatched actions can default-allow |
| Export Quotes | Providers, shipment requests, freight evidence, sales drafts and review | Synchronous API | Implemented but migration is not in normal startup |

`backend/agents/workflow.py` is only a protocol scaffold. `backend/agents/mock_catalog.py` still supplies demo registry metadata for some agent cards and must not be treated as workflow evidence.

Two adjacent supplier capabilities are mounted in addition to the ten agent domains:

- **Supplier Onboarding** provides invitation/application and onboarding operations. Its migration is called first during normal FastAPI startup.
- **Supplier Portal** provides supplier-facing profile/portal routes. Its router is mounted, but `portal_migration.py` is not called by `backend/main.py`; routes can return 503 until that separate schema migration is performed.

## 5. End-to-end business flow

```mermaid
flowchart LR
    A[Public supplier evidence] --> B[Discovery lead]
    B --> C{Admin review}
    C -->|approve/link| D[Qualification]
    D --> E{Qualification review}
    E -->|approve| F[Catalog import]
    F --> G{Row and import review}
    G -->|publish| H[Versioned verified offers]
    H --> I[Stock freshness and proposals]
    I -->|approved update| H

    J[Buyer discovery] --> K{Buyer review}
    L[Enquiry, file, or email RFQ] --> M[RFQ revisions]
    N[Buyer activity sources] --> O[Intent signals]
    K --> P[Canonical buyer]
    P --> M
    P --> O
    M --> Q[Normalized requirement]
    O --> Q
    H --> R[Matching and allocations]
    Q --> R
    R --> S{Shortlist review}
    S --> T[Pricing, freight, FX and margin]
    T --> U{Operations authorization}
    U --> V[Immutable approved draft binding]
    V --> W{Exact communication approval}
    W --> X[Local outbox or gated Resend send]

    classDef gate fill:#fff2b2,stroke:#8a6d00,color:#222;
    class C,E,G,K,S,U,W gate;
```

Order contracts, payments, carrier booking, shipment execution, and autonomous negotiation are not complete product workflows in this codebase.

## 6. Supplier scraper design

Primary evidence: `backend/agents/supplier_discovery/{api,workflow,providers,safety,extraction,storage,diagnostics,scheduling,control}.py` and `schema.sql`.

The implemented LangGraph stages are exactly `search → crawl → extract → validate → deduplicate_and_save → finish`.

```mermaid
flowchart TB
    manual[Admin manual job]
    schedule[Persisted schedule<br/>city/product rotation]
    preview[Preview request]

    gate{Auth, origin, policy,<br/>budget and configuration}
    query[Build bounded queries]
    cache{Cached search result?}
    serp[SerpApi DuckDuckGo search]
    ledger[(Search budget ledger)]
    urls[Normalize and deduplicate URLs]
    safety{Safe-fetch checks}
    robots[robots.txt and source policy]
    fetch[Bounded HTTP fetch]
    extract[Extract company, city,<br/>contact, products and evidence]
    useful{Enough source evidence?}
    dedupe{Lead/vendor/enquiry duplicate?}
    persist[Persist lead, source,<br/>attempt and activity]
    review{Admin review}
    vendor[Link or promote supplier]
    diag[Job report and diagnostics]

    manual --> gate
    schedule --> gate
    preview --> gate
    gate --> query
    query --> cache
    cache -->|yes| urls
    cache -->|no| serp
    serp <--> ledger
    serp --> urls
    urls --> safety
    safety -->|public and permitted| robots
    safety -->|private/unsafe| diag
    robots -->|allowed| fetch
    robots -->|blocked| diag
    fetch -->|valid bounded response| extract
    fetch -->|timeout/type/size failure| diag
    extract --> useful
    useful -->|no| diag
    useful -->|yes| dedupe
    dedupe -->|new| persist
    dedupe -->|duplicate| diag
    persist --> review
    review -->|approve/link| vendor
    review -->|dismiss/duplicate/reopen| persist
    vendor --> diag
```

### Supplier discovery controls and behavior

- Search is DuckDuckGo through SerpApi; `DISCOVERY_SEARCH_PROVIDER` is documented but is not an active selector.
- `DISCOVERY_SOURCE_POLICY`, seed URLs, allowed domains, maximum page count, quota, reserve, and cache duration bound a run.
- Safe fetching rejects unsafe/private targets and applies source policy, robots handling, size limits, and cancellation checks.
- Safe fetching pins public DNS results, rejects private/reserved/mixed DNS responses, revalidates redirects, and caps a fetched page at 2 MiB.
- Extraction retains public evidence. A company is skipped when the page cannot support the claimed lead.
- Duplicate checking spans discovery records and shared business records. Marking a lead duplicate records a relationship; it is not a data merge.
- Leads remain `Pending Review` until an Admin acts.
- Cancellation is checked during work. On backend restart, queued/running discovery jobs are marked failed rather than blindly resumed.
- The scheduler wakes every five seconds but only starts due, enabled, policy-compliant work.

Owned persistence includes `discovery_leads`, `discovery_jobs`, `discovery_sources`, `discovery_attempts`, `discovery_activity`, `discovery_search_results`, `discovery_schedule`, and `discovery_provider_check`, plus a settings-based search ledger.

## 7. Buyer scraper design

Primary evidence: `backend/agents/buyer_discovery/{api,management,control,workflow,providers,candidates,ai,jobs,progress,scheduler,storage}.py` and `schema.sql`.

```mermaid
flowchart TB
    scope[Admin scope:<br/>market, city, industry,<br/>product and buyer kind]
    preview[Preview and blockers]
    live{Live and confirmation gates}
    provider{Configured provider}
    searx[SearXNG]
    ddg[DuckDuckGo through SerpApi]
    pages[Shared safe page fetch]
    candidate[Buyer candidate checks<br/>and supplier exclusion]
    ai{AI authorized?}
    enrich[Optional Gemini enrichment]
    score[Evidence scoring and missing fields]
    duplicate{Duplicate buyer/lead?}
    pending[Pending Review lead]
    human{Admin decision}
    canonical[Link/create canonical buyer]
    intent[Buyer Intent source]

    scope --> preview --> live
    live -->|authorized| provider
    provider --> searx
    provider --> ddg
    searx --> pages
    ddg --> pages
    pages --> candidate
    candidate --> ai
    ai -->|yes| enrich --> score
    ai -->|no| score
    score --> duplicate
    duplicate -->|new| pending
    duplicate -->|existing| human
    pending --> human
    human -->|approve and link| canonical
    human -->|reject/duplicate/reopen| pending
    canonical --> intent
```

Buyer discovery reuses supplier discovery search/safety code and the shared search ledger, supplier qualification's Gemini gateway, buyer-foundation prompts, and Operations configuration checks. Live execution, AI, and recurring schedules have separate default-off authorization flags. Manual runs use a FastAPI background task; scheduled runs use a five-second loop. Restart recovery fails queued/running jobs rather than replaying them.

The current working tree also recognizes evidence of bulk-buying startups, online shops, retailers and brands in international candidate pages. This is a heuristic candidate classification, not verified purchasing volume. A checked-in UN M49 country table blocks Asian and unknown buyer markets at preflight, scheduling, page evidence validation and lead approval. Existing saved scopes are preserved but blocked until corrected.

## 8. Startup, workers, and recovery

```mermaid
sequenceDiagram
    participant U as Uvicorn
    participant L as FastAPI lifespan
    participant DB as SQLite
    participant W as Workers/Schedulers

    U->>L: start application
    L->>DB: migrate supplier onboarding
    L->>DB: migrate discovery and qualification
    L->>DB: migrate catalog and stock/drafts
    L->>DB: migrate buyer foundation/discovery/RFQ
    L->>DB: migrate email workspace/intent/matching
    L->>DB: migrate operations
    Note over L,DB: Export Quotes migration is absent here
    alt CARDBOARD_RECOVERY_MODE = 1
        L-->>U: expose routes without recovery/loops
    else normal mode
        L->>DB: recover RFQ, intent, matching
        L->>W: start matching and intent workers
        L->>DB: recover buyer scheduler and stock
        L->>W: start buyer scheduler and stock worker
        L->>DB: recover catalog
        L->>W: start catalog worker
        L->>DB: fail interrupted supplier discovery jobs
        L->>W: start supplier discovery scheduler
        L->>DB: fail interrupted qualification jobs
        L->>W: start qualification worker
        L-->>U: ready
    end
    U->>L: shutdown
    L->>W: cancel and await tasks
```

| Runtime loop | Trigger/queue | Recovery |
|---|---|---|
| Supplier Discovery scheduler | Persisted schedule, five-second tick | Interrupted jobs marked failed |
| Supplier Qualification worker | Qualification job table | Running jobs marked failed |
| Catalog worker | Catalog import queue | Workflow-specific recovery |
| Stock worker | Stock/request jobs | Workflow-specific recovery |
| Buyer Discovery scheduler | Persisted settings, five-second loop | Queued/running jobs failed |
| Buyer Intent worker | Intent job table | Recovery before worker start |
| Buyer Matching worker | Match job table and route dispatch | Recovery before worker start; dual dispatch deserves review |
| RFQ/email work | Request-triggered/database state | Module-specific recovery and reconciliation |
| Operations/Export Quotes | Synchronous API calls | No dedicated worker |

## 9. Shared data architecture

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : authenticates
    USERS ||--o{ AUDIT_RECORDS : acts
    VENDORS ||--o{ DISCOVERY_LEADS : may_link
    VENDORS ||--o{ QUALIFICATION_JOBS : evaluated_by
    VENDORS ||--o{ CATALOG_IMPORTS : supplies
    CATALOG_IMPORTS ||--o{ CATALOG_ROWS : contains
    CATALOG_ROWS ||--o{ CATALOG_OFFERS : publishes
    CATALOG_OFFERS ||--o{ STOCK_WATCHES : monitored_by
    STOCK_WATCHES ||--o{ STOCK_PROPOSALS : proposes
    BUYERS ||--o{ BUYER_DISCOVERY_LEADS : may_link
    BUYERS ||--o{ BUYER_RFQS : submits
    BUYERS ||--o{ INTENT_SIGNALS : generates
    BUYER_RFQS ||--o{ MATCH_REQUIREMENTS : becomes
    INTENT_SIGNALS ||--o{ MATCH_REQUIREMENTS : becomes
    MATCH_REQUIREMENTS ||--o{ MATCH_CANDIDATES : evaluates
    CATALOG_OFFERS ||--o{ MATCH_CANDIDATES : considered
    MATCH_CANDIDATES ||--o{ MATCH_ALLOCATIONS : allocates
    MATCH_ALLOCATIONS ||--o{ OPS_EVALUATIONS : priced_by
    OPS_EVALUATIONS ||--o{ OPS_DECISIONS : authorized_by
    EMAIL_DRAFTS ||--o{ EMAIL_REVISIONS : versions
    EMAIL_REVISIONS ||--o{ EMAIL_APPROVALS : approved_as
    EMAIL_REVISIONS ||--o{ SEND_ATTEMPTS : sends
```

This ER diagram intentionally shows bounded concepts rather than pretending all schemas are normalized under these exact names. Canonical table definitions remain distributed across `frontend/lib/trade/db.ts`, agent `schema.sql` files, inline migrations, and the Export Quotes migration.

Data trust progresses as follows:

```mermaid
flowchart LR
    raw[Untrusted web, form,<br/>file or email input]
    evidence[Stored source evidence<br/>and original artifact]
    parsed[Parsed candidate/row/signal]
    pending[Pending human review]
    canonical[Approved canonical record]
    versioned[Versioned offer,<br/>requirement or policy]
    decision[Authorized commercial decision]
    communication[Approved exact communication]
    audit[Immutable audit/history]

    raw --> evidence --> parsed --> pending --> canonical --> versioned --> decision --> communication --> audit
```

Supplier identity, supplier costs, internal freight assumptions, and margins are internal data. Buyer-facing communications must be produced only after policy, pricing, and exact-draft review.

## 10. Authentication and trust boundaries

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as Next.js
    participant F as FastAPI guard
    participant DB as users/sessions
    participant R as Agent route

    B->>N: request with cp_session
    N->>F: proxy request and cookie
    F->>DB: lookup session, expiry, active user, role
    DB-->>F: identity
    alt permitted
        F->>R: execute route
        R-->>N: response plus DB fingerprint
        N-->>B: same-origin response
    else denied
        F-->>N: 401 or 403
    end
```

Important as-built caveats:

- Supplier discovery has the main Admin guard and write-Origin check; buyer modules contain related but not identical guards.
- Some buyer GET routes permit any authenticated user, while mutations require review/Admin capabilities.
- FastAPI CORS permits GET from local Next.js origins; writes normally travel through same-origin Next.js proxies.
- The Resend webhook uses provider-specific verification rather than the session cookie.
- Sales inventory export currently requires policy review because it can expose internal supplier/cost data.
- Attachment malware scanning is optional and not uniformly guaranteed across every draft path.

## 11. External integrations and gates

| Integration | Use | Principal gates |
|---|---|---|
| SerpApi | DuckDuckGo supplier/buyer search | API key, test mode, policy, cache, quota and reserve |
| SearXNG | Optional buyer search | URL plus buyer live/schedule authorization |
| Public websites | Supplier/buyer evidence | source policy, safe fetch, robots, limits |
| Google Gemini | Extraction/evaluation/enrichment | workload key selection, quota/cost and per-agent authorization |
| Resend | Outbound email and inbound webhook | environment, domain, live-send, inbound, signature and sender settings |
| ClamAV | Optional attachment scanning | executable availability and scan requirement flag |
| Local outbox | Development/legacy email artifacts | filesystem only; not proof of delivery |

## 12. Known architectural constraints

1. Export Quotes tables are not migrated by `backend/main.py`; a fresh database may return 503 for that module.
2. Supplier Portal is mounted without its portal migration in normal startup and can likewise return 503.
3. Next.js and FastAPI both write the same SQLite database, and production scaling beyond the proven single coordinator is unsafe without further work.
4. Authentication and Origin checks are duplicated and inconsistent across routers.
5. RFQ extraction exists in both the Buyer RFQ module and email workspace adapter.
6. Buyer Matching can be dispatched by a route task and a polling worker; other manual routes also mix background tasks with polling workers.
7. Operations policy can allow actions that lack an explicit configured rule.
8. Search reserve defaults can conflict with the monthly search limit.
9. Buyer Discovery previously reset a detected duplicate to `Pending Review` in its normal-mode save path; the current working tree preserves `Duplicate` and includes a regression test.
10. Live provider readiness is configuration-dependent and is not demonstrated merely by local tests.
11. Data retention, malware scanning, backup/restore, and distributed recovery need explicit production standards.
12. Older UI registry and legacy sendout paths coexist with governed agent workflows; `/api/v1/agents` is not authoritative for implementation status.

## 13. Verification map

| Concern | Source of truth |
|---|---|
| Mounted routes and startup order | `backend/main.py` |
| Local process launch | `start-local.ps1`, `backend/run.py`, `frontend/package.json` |
| Base DB and sessions | `frontend/lib/trade/db.ts`, `auth.ts` |
| Supplier scraper | `backend/agents/supplier_discovery/` |
| Supplier onboarding and portal | `backend/agents/supplier_discovery/onboarding.py`, `portal.py`, `portal_migration.py` |
| Buyer scraper | `backend/agents/buyer_discovery/` |
| AI gateway | `backend/agents/supplier_qualification/gemini.py` |
| Catalog pipeline | `backend/agents/supplier_catalog_intake/` |
| Stock/email pipeline | `backend/agents/supplier_stock_monitor/` |
| Buyer workflows | `backend/agents/buyer_rfq/`, `buyer_intent/`, `buyer_matching/` |
| Commercial controls | `backend/agents/operations/`, `export_quotes/` |
| Frontend proxies and views | `frontend/app/api/console/`, `frontend/components/console/` |
| Recorded behavior | `backend/tests/`, `frontend/scripts/` |

