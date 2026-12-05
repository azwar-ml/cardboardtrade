# Three-server growth architecture

> **Status 2026-12-02 (D-011):** confirmed by the owner as the hosting target, with PostgreSQL as the database. Hosting starts only after the product is complete and validated locally.

> Proposed design, 2026-11-29. This extends the [as-built design](AS_BUILT_SYSTEM_DESIGN.md) and [overall target design](TARGET_SYSTEM_DESIGN.md). Nothing in this document claims the Rust crawler, WhatsApp integration, or distributed deployment already exists.

> **Storage decision 2026-12-03 (D-018):** Local development uses SQLite and local files. Deployment uses PostgreSQL on one of the three hosts and Cloudinary for documents. Select the PostgreSQL host after measuring round trips and latency on the trade flows.

## Decision

Use three **deployment roles**, with a clear owner for each operation. A role can have replicas later. PostgreSQL, object storage, and a durable queue are supporting infrastructure; they are not extra application roles. The three roles must not share a writable SQLite file.

| Role | Owns | Excludes |
|---|---|---|
| 1. Storefront | Public site, buyer/supplier registration and login, self-service profiles, enquiries, supplier catalog submission, basic account pages, consent capture | Crawling, bulk research, pricing authority, message dispatch |
| 2. Research | Rust search/source connectors, permitted website crawling, extraction, evidence, entity resolution suggestions, source refresh | User sessions, final party approval, outbound sales messages, quotations |
| 3. Trade operations | Admin/Sales console, supplier and buyer workflows, RFQ, intent, matching, catalog/stock, pricing, policy, email, WhatsApp, approvals and audit | Unbounded public-web fetching |

```mermaid
flowchart LR
    U[Buyer or supplier] --> S1[1 Storefront<br/>Next.js]
    A[Admin or Sales] --> S3[3 Trade operations<br/>API and workers]
    S1 -->|authenticated commands| S3
    S3 -->|research request with scope and budget| Q[(Durable queue)]
    Q --> S2[2 Research<br/>Rust connectors and crawler]
    S2 -->|evidence and candidate events| Q
    Q --> S3
    S1 -->|public and account data through API| DB[(PostgreSQL)]
    S3 --> DB
    S2 -->|research-owned schema| DB
    S2 --> OBJ[(Object storage<br/>source snapshots)]
    S3 --> OBJ
    S2 --> W[Permitted public websites<br/>and approved source APIs]
    S3 --> E[Email provider]
    S3 --> WA[WhatsApp Business Platform]
```

The diagram shows logical access. In implementation, Storefront writes business data through Trade Operations APIs; Research writes only its own research schema. Use separate database credentials and an outbox/inbox contract. Keep the storefront available if research is down. A failed email provider must not block registrations.

## Buyer and supplier acquisition model

### Geographic and buyer eligibility contract

- **Suppliers:** operating and supplying from Pakistan only. A Pakistani word on a web page is weak evidence; verify a Pakistani business address or facility, business identity, and ability to fulfill the offered product. Overseas supplier records remain outside the sourcing pool.
- **Buyers:** organizations or bulk purchasers located outside Asia. Use the UN M49 Asia region for a consistent country rule, normalized ISO country codes, and an explicit `Unknown geography` review state. This excludes UAE, Saudi Arabia, Türkiye, and other Western Asian markets even if they were previously listed as export targets. A buyer's delivery destination and operating country are separate fields; both must be captured.
- **Buyer segments:** manufacturers, brands, established startups, early-stage startups with a real bulk packaging requirement, wholesalers, distributors, retailers, shops, ecommerce sellers, fulfillment operators, and other bulk purchasers. B2C retail sales of a few boxes are outside the initial trading workflow; a small shop buying commercial quantities is eligible.
- **Qualification:** classify `business role`, `buyer segment`, `bulk quantity`, `purchase horizon`, and `evidence strength` separately. Do not reject a startup or shop simply because it lacks a manufacturing keyword. Do not promote a buyer whose location is unknown into an eligible outbound lead.
- **Existing records:** preserve their history. Mark out-of-scope Asian buyers and non-Pakistani suppliers as inactive for new sourcing/research; do not erase enquiries, RFQs, audit, or past quotations.

Use [UN M49 geographic regions](https://unstats.un.org/unsd/methodology/m49/) as the versioned classification source. The business rule is narrower than geographic reachability: shipping, payment, margin and trade compliance still decide which eligible markets can be quoted.

Use two complementary paths:

1. **Inbound:** companies register directly, verify email/phone, describe their role and products, upload evidence, and consent to specific contact channels. Their self-asserted claims remain unverified until checks pass.
2. **Outbound research:** approved sources produce evidence-backed candidate organizations. Research never creates a verified trading party on its own. An operations rule or reviewer promotes candidates, and the company may later claim its profile.

For suppliers, collect factory versus trader role, Pakistani location, manufacturing capabilities, product families, materials, GSM/ply, sizes, print options, MOQ, capacity, lead times, certifications, export ability, catalog source, and freshness. Verify a company before offers become eligible for matching.

For buyers, collect country, industry, packaging use case, company role, buying volume, delivery destination, contact channel, and observed need. A public comment or vague keyword is a weak signal; an RFQ or verified registration is a strong signal. Do not infer a person's consent from a public post.

### Research priorities

| Priority | Source type | Intended use |
|---|---|---|
| 1 | Direct registration, referrals, trade associations, supplier catalogs, public company websites | Best evidence and direct relationship |
| 2 | Licensed directories and approved search APIs | Find organization and its official domain |
| 3 | Approved Maps/places and directory APIs | Discovery or interactive lookup within their terms; store only permitted fields |
| 4 | Authorized social APIs | Narrow signals for permitted accounts/content; assess access and retention per connector |
| 5 | Comments, follower lists, private or login-gated social content | Exclude from bulk lead harvesting unless an explicit licensed/authorized use is established |

Google's Places policies prohibit extracting or storing bulk Maps content outside its services. A Place ID has a specific storage exception, but it is not permission to build a copied Maps business database. Meta social access is permission- and product-specific; plan Facebook/Instagram connectors only after identifying an allowed endpoint, scope, retention rule and use case. Yelp and Yellow Pages connectors need their own approved API/license review. A provider name in a research plan does not authorize scraping it.

## Rust research service

```mermaid
flowchart TB
    P[Research plan<br/>supplier or buyer, markets,<br/>categories, source policy, budget]
    L[Scheduler and job lease]
    C[Source connector registry]
    API[Approved API or licensed feed]
    WEB[Official company website crawler]
    F[URL frontier and dedupe]
    SAFE[DNS and redirect checks<br/>robots, rate and size limits]
    SNAP[Source snapshot and hash]
    EX[Deterministic extraction]
    AI[Optional bounded AI enrichment]
    ER[Entity resolution]
    SC[Role and fit score]
    OUT[Candidate plus evidence event]
    DLQ[Retry or dead-letter review]

    P --> L --> C
    C --> API --> SNAP
    C --> WEB --> F --> SAFE --> SNAP
    SAFE -->|failure| DLQ
    SNAP --> EX --> AI --> ER --> SC --> OUT
```

Recommended Rust components are a bounded HTTP client, HTML parser, robots/source policy evaluator, connector trait, job lease consumer, extraction schemas, and telemetry. Browser rendering is a separate expensive worker mode for approved sites that genuinely require it. Rust improves throughput and resource control; discovery quality comes from better source selection, query design, evidence validation, and deduplication.

Each research job has a market, product taxonomy, buyer/supplier role, maximum search calls, maximum pages, per-domain concurrency, cost ceiling, time limit, allowed source connectors, and cancellation token. Workers record search terms, source URL, final URL, retrieval time, content hash, permitted storage class, parser version, extracted fields, field-level evidence, confidence, and skip reason. Use per-domain throttling and backoff; no proxy rotation to evade access restrictions.

### Better discovery strategy

- **Supplier:** start from Pakistani packaging category and city combinations, trade associations, exporter/manufacturer directories, public company websites, and referrals. Distinguish actual manufacturers from traders. Validate capability against product pages and catalogs, then use direct onboarding for current price and stock.
- **Buyer:** select target markets outside Asia and segments first, then search businesses that use packaging: food, produce, appliances, electronics, ecommerce, brands, startups, wholesalers, retailers, and bulk-buying shops. Score the company's packaging need from its own products and operations, not merely a directory category.
- **Website graph:** use an approved directory/API only as a pointer when permitted, then crawl the company's own official domain under the website policy. Cross-check domain, brand, address and contact provenance before merging records.
- **Change detection:** revisit high-value official pages at a risk-based interval using ETag/Last-Modified or content hash; preserve versions and suppress unchanged alerts.
- **Entity resolution:** normalize names, domains, phone numbers and addresses; combine exact keys with fuzzy review. A social account alone does not prove a legal entity.
- **Lead quality:** rank by role fit, product fit, country, contactability, recency, independent evidence, and missing critical fields. Keep separate supplier and buyer scoring models and report precision from reviewed samples.

## Trade operations and messaging

The third role receives candidate events and owns canonical parties, approvals, catalog offers, inventory, RFQs, matching, quotations and communication. It should expose one command API to the storefront and research service, with idempotency keys and audit events. Email and WhatsApp share a conversation model but retain separate channel adapters, policies, templates, provider IDs, rate limits and delivery states.

```mermaid
flowchart LR
    C[Candidate or registration] --> V[Verify organization and role]
    V --> O[Canonical supplier or buyer]
    O --> B[Qualification, catalog,<br/>RFQ or intent]
    B --> M[Matching and quote rules]
    M --> G{Policy gate}
    G -->|routine within approved limits| D[Approved channel template]
    G -->|exception or high risk| H[Human approval]
    H --> D
    D --> X[Transactional outbox]
    X --> EM[Email adapter]
    X --> WA[WhatsApp adapter]
    EM --> I[Verified inbound webhooks]
    WA --> I
    I --> R[Conversation, stock or RFQ processing]
```

The messaging policy records contact basis, channel preference, opt-out, suppression list, jurisdiction, approved template, conversation state, and provider result. Use official WhatsApp Business Platform endpoints and approved templates where required. Preserve an uncertain-send state and reconcile provider results before retrying. Publicly found phone numbers are not treated as permission for automated WhatsApp outreach.

Human approval remains mandatory for payments/bank changes, contracts and binding purchase orders, identity or fraud flags, compliance exceptions, material pricing exceptions, large or unusual commitments, and disputed delivery. Standard discovery, extraction, matching, stock requests and routine communication can execute automatically only within approved rules and evidenced confidence thresholds.

## Data and failure boundaries

| Concern | Design rule |
|---|---|
| Database | PostgreSQL with owned schemas, migrations, backups and separate role credentials |
| Files | Cloudinary for private document originals. Store version identifiers and content hashes in PostgreSQL. Verify authorization, retention, quarantine and restore before activation. |
| Jobs | Durable queue, lease, heartbeat, retry cap, dead letter, idempotency and replay |
| Identity | One identity/permission model across public accounts, Sales, Admin and service credentials |
| Provider failure | Circuit breaker and backoff; no fabricated evidence or silent fallback to an unapproved source |
| Data lineage | Source claim → candidate → verified party → versioned offer/RFQ → quote → communication |
| Privacy | Minimize personal data, honor deletion/opt-out, control retention and export |
| Security | Scraper network isolation, SSRF controls, attachment scan, webhook signatures, secrets management |
| Observability | Correlation ID, per-source yield, cost, error, freshness, review accuracy and message delivery |

## Delivery plan

1. **Define markets and evidence standard.** Pick the first 2–3 non-Asian buyer countries, 3–5 packaging segments and Pakistani supplier regions. Measure today's discovery precision, duplicate rate, cost per verified lead and RFQ conversion.
2. **Stabilize current system.** Resolve Portal and Export Quotes migrations, centralize auth and source policy, preserve business data, and establish backup/restore tests.
3. **Build registration and party API.** Buyer/supplier accounts, role verification, profile claim, consent, uploads, and account status. Keep the existing public site during transition.
4. **Build Rust research pilot.** One supplier website connector and one buyer website connector, a small approved search source, evidence schema, queue, and review UI. Compare against the existing Python discovery paths on the same controlled sample.
5. **Add approved source connectors.** Introduce each directory, Maps/places or social API only after access, storage, cost, rate and use permissions are recorded. Track yield and quality by source.
6. **Move workflows to the third role.** Canonical party, catalog, RFQ, matching and policy commands; durable jobs and versioned events. Retire shared SQLite writes after integrity comparison and cutover rehearsal.
7. **Unify communication.** Migrate email to a transactional outbox, add WhatsApp Business integration for consented contacts, reconcile webhooks, and enforce approval rules.
8. **Scale from evidence.** Increase research worker replicas only after precision, provider allowance, job recovery, and review capacity meet targets.

Pilot acceptance: at least 95% of promoted leads have an official or independently corroborated company source; no unapproved connector calls; no private-network fetch; duplicate jobs yield one canonical candidate; source restrictions are enforced; every message has contact basis and audit; provider outages do not block storefront registration. The 95% threshold is a proposed product target, not a measured current result.

## Decisions to make before implementation

| Decision | Recommended starting point |
|---|---|
| Initial buyer markets | Choose 2–3 non-Asian markets based on actual shipping and sales capability |
| Initial product scope | Choose 3–5 well-specified packaging categories |
| Source contracts | Official sites and explicitly approved search/directory feeds first |
| Database | PostgreSQL with controlled migration from SQLite |
| Queue | One durable queue with job leases and dead-letter handling |
| Rust scope | Research and fetching only; keep commercial rules in Trade Operations |
| Messaging | Email first; WhatsApp after business verification, templates and consent design |
| Human gates | Financial, legal, identity, compliance and exceptional commercial commitments |

## Platform references checked

- [Google Places API policies](https://developers.google.com/maps/documentation/places/web-service/policies) and [Place ID storage exception](https://developers.google.com/maps/documentation/places/web-service/place-id)
- [Meta Instagram API changes and permissions](https://developers.facebook.com/documentation/instagram/platform/instagram-api/changelog/) and [Graph API rate limits](https://developers.facebook.com/docs/graph-api/overview/rate-limiting/)
- [Meta WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/) and [message templates](https://developers.facebook.com/docs/graph-api/reference/whats-app-business-account/message_templates/)
- [Yelp developer rate limiting and API terms review](https://docs.developer.yelp.com/docs/places-rate-limiting)

Platform permissions and terms change. Verify each connector's current contract during implementation.
