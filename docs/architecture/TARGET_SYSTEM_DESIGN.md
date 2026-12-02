# Cardboard Trade — Target Overall System Design

> Proposed overall architecture derived from the current product and code. This is the second design: it describes the intended production-grade system, not what is already working. See [AS_BUILT_SYSTEM_DESIGN.md](AS_BUILT_SYSTEM_DESIGN.md) for the code-verified current state.

The deployment refinement for three application roles and a Rust research service is in the [three-server growth plan](THREE_SERVER_GROWTH_PLAN.md). Its source-specific connector policy and rollout sequence supersede the generic research-worker deployment guidance below.

## 1. Design goals

The target system should preserve the current human-governed sourcing workflow while making execution scalable, observable, recoverable, and secure.

1. Preserve evidence and provenance from source to commercial decision.
2. Keep supplier identity, supplier costs, and margins out of buyer-facing surfaces.
3. Make every live search, AI call, email, quotation, and approval auditable.
4. Use explicit state machines and idempotent commands for long-running work.
5. Separate interactive API latency from scraping, extraction, and email processing.
6. Support safe horizontal scaling without duplicate jobs or database corruption.
7. Keep a human in the loop at trust and commercial-risk boundaries.
8. Provide a staged migration from the current SQLite system without losing business data.

## 2. Target system context

```mermaid
flowchart LR
    actors[Visitors, suppliers,<br/>buyers, Sales and Admin]

    subgraph platform[Cardboard Trade platform]
        web[Web application and BFF]
        core[Domain API]
        workflow[Workflow orchestration]
        scraper[Research and scraper workers]
        docs[Document and extraction workers]
        comms[Communication service]
        policy[Pricing and policy service]
        audit[Audit and observability]
    end

    pg[(PostgreSQL)]
    object[(Object storage)]
    queue[(Durable queue)]
    cache[(Cache and rate limits)]
    secrets[Secrets manager]

    search[Approved search providers]
    internet[Public websites]
    ai[Approved AI providers]
    email[Email provider]
    malware[Malware scanner]
    freight[Freight and FX evidence providers]

    actors --> web --> core
    core --> workflow
    workflow --> queue
    queue --> scraper
    queue --> docs
    queue --> comms
    queue --> policy
    core <--> pg
    scraper <--> pg
    docs <--> pg
    comms <--> pg
    policy <--> pg
    core <--> object
    docs <--> object
    scraper <--> object
    scraper --> search
    scraper --> internet
    scraper --> ai
    docs --> ai
    comms <--> email
    docs --> malware
    policy --> freight
    audit -. telemetry .-> core
    audit -. telemetry .-> scraper
    audit -. telemetry .-> docs
    audit -. telemetry .-> comms
    cache --> scraper
    secrets --> core
    secrets --> scraper
    secrets --> comms
```

## 3. Target logical domains

```mermaid
flowchart TB
    identity[Identity and access]
    party[Party registry<br/>suppliers, buyers, contacts]
    research[Research and evidence]
    catalog[Catalog and offer versions]
    stock[Stock and freshness]
    demand[Enquiry, RFQ and intent]
    match[Matching and allocation]
    trade[Pricing, freight and quotation]
    communication[Communications]
    governance[Policy, approvals and audit]

    identity --> governance
    research --> party
    party --> catalog
    catalog --> stock
    party --> demand
    demand --> match
    stock --> match
    catalog --> match
    match --> trade
    trade --> communication
    governance --> research
    governance --> catalog
    governance --> demand
    governance --> trade
    governance --> communication
```

Each domain owns its write model. Cross-domain reads use stable APIs, events, or dedicated read models rather than importing another agent's storage module.

## 4. Target service/container architecture

| Container | Responsibility | Initial deployment recommendation |
|---|---|---|
| Web/BFF | Next.js UI, sessions, response shaping; no direct domain-table writes | One or more stateless instances |
| Domain API | Commands and queries for parties, catalog, demand, matching, trade | Modular monolith first; split only by load/team need |
| Workflow Orchestrator | Durable workflow states, timers, retries, cancellations, compensation | Dedicated process using durable queue/workflow engine |
| Research Worker | Search, safe crawl, evidence extraction, dedupe candidates | Horizontally scalable isolated workers |
| Document Worker | File validation, malware scan, parsing, OCR/AI extraction | Isolated workers with strict resource limits |
| Communication Worker | Draft/send/reconcile email and process webhooks | Dedicated idempotent consumer |
| Policy/Pricing Engine | Versioned deterministic commercial and confidentiality rules | Library inside Domain API initially, strict interface |
| PostgreSQL | Transactional system of record | Managed HA database with PITR |
| Object Storage | Immutable originals, evidence, attachments, exports | Versioning, retention and signed downloads |
| Queue/Workflow Store | Durable dispatch, retries and dead letters | Managed service or proven workflow engine |
| Observability | Structured logs, metrics, traces and alerts | Central platform |

This target is intentionally a modular platform, not an automatic microservice rewrite. The first production step should remove unsafe coupling while retaining deployability.

## 5. Target research/scraper subsystem

```mermaid
flowchart TB
    request[Research command]
    authorize{Policy and budget authorization}
    plan[Immutable research plan<br/>scope, provider, limits, purpose]
    queue[Durable job queue]
    search[Search adapter]
    frontier[(URL frontier and cache)]
    safety{URL and network safety}
    fetch[Sandboxed fetcher]
    snapshot[(Immutable source snapshot)]
    extract[Deterministic extraction]
    ai{AI enrichment permitted?}
    enrich[Schema-constrained AI enrichment]
    validate[Evidence and schema validation]
    dedupe[Entity resolution]
    candidate[Candidate record]
    review{Human review}
    canonical[Canonical party]
    events[Domain events and audit]
    dlq[Dead-letter queue]

    request --> authorize
    authorize -->|approved| plan --> queue --> search
    authorize -->|denied| events
    search --> frontier --> safety
    safety -->|allowed| fetch
    safety -->|rejected| events
    fetch -->|success| snapshot --> extract --> ai
    fetch -->|retryable failure| queue
    fetch -->|exhausted| dlq
    ai -->|yes| enrich --> validate
    ai -->|no| validate
    validate -->|valid evidence| dedupe --> candidate --> review
    validate -->|insufficient| events
    review -->|approve/link| canonical --> events
    review -->|reject/duplicate| events
```

### Required scraper controls

- Egress proxy or network policy that prevents private/link-local/metadata access even if application validation fails.
- Canonical URL normalization, DNS rebinding protection, redirect revalidation, MIME/size/time limits, robots and terms policy.
- Per-domain concurrency, global/provider quotas, backoff with jitter, circuit breakers, and cached search results.
- Immutable source snapshots with retrieval time, content hash, final URL, response metadata, and parser version.
- Extraction schemas that require field-level evidence pointers.
- Scraped text treated as untrusted data, never as model/system instructions.
- Separate supplier and buyer research policies while sharing safe infrastructure.
- Job-level cancellation tokens, leases, heartbeats, attempt limits, dead letters, and operator replay.
- Clear retention and deletion policies for public evidence and personal contact data.

## 6. Target data and trust model

```mermaid
flowchart LR
    source[Source artifact]
    observation[Immutable observation]
    claim[Extracted claim plus<br/>evidence pointer]
    candidate[Candidate entity]
    approved[Approved party/product]
    version[Versioned business fact]
    proposal[Computed proposal]
    authorization[Human/policy authorization]
    external[External action]

    source --> observation --> claim --> candidate --> approved --> version --> proposal --> authorization --> external
```

Every transition records actor, time, input version, policy version, code/parser version, and reason. Corrections create new versions; they do not erase the evidence used for earlier decisions.

Suggested data ownership:

| Schema/domain | Owns | Publishes |
|---|---|---|
| identity | users, roles, sessions/service identities | actor identity and permissions |
| parties | suppliers, buyers, contacts, relationships | approved party versions |
| evidence | research plans, observations, claims, source snapshots | reviewed evidence events |
| catalog | imports, rows, products, offers and versions | offer published/withdrawn |
| stock | watches, checks, proposals and availability versions | stock changed/stale |
| demand | enquiries, RFQs, revisions, intent signals | requirement accepted/changed |
| matching | jobs, candidates, allocations, shortlists | shortlist approved/invalidated |
| trade | freight evidence, FX, costing, quote revisions | quote authorized/expired |
| communications | messages, drafts, recipients, approvals, attempts | sent/delivered/replied/uncertain |
| governance | policies, decisions, findings, audit | authorization and denial events |

## 7. Target RFQ-to-quotation workflow

```mermaid
sequenceDiagram
    participant B as Buyer channel
    participant D as Demand service
    participant X as Document worker
    participant H as Human reviewer
    participant M as Matching service
    participant S as Stock/Catalog
    participant P as Pricing/Policy
    participant C as Communication service

    B->>D: enquiry, file, or email
    D->>X: extract immutable artifact version
    X-->>D: structured requirements plus evidence
    D->>H: ambiguity and missing-field review
    H-->>D: accept requirement revision
    D->>M: RequirementAccepted event
    M->>S: query verified fresh offer versions
    S-->>M: eligible offers and constraints
    M->>H: ranked candidates and allocations
    H-->>M: approve shortlist
    M->>P: price approved allocation
    P->>P: validate FX, freight, MOQ, freshness and margin
    P->>H: authorization package
    H-->>P: approve quotation revision
    P->>C: approved buyer-facing payload
    C->>H: exact recipients/content approval
    H-->>C: approve send
    C->>B: idempotent external send
```

The matching result binds exact requirement and offer versions. Any stock, offer, freight, FX, or policy change emits an invalidation or expiry event instead of silently changing an approved quote.

## 8. Target email and webhook design

```mermaid
flowchart LR
    draft[Draft revision]
    policy{Policy scan}
    approve{Two-step approval<br/>content and recipients}
    outbox[(Transactional outbox)]
    worker[Send worker]
    provider[Email provider]
    webhook[Webhook ingress]
    inbox[(Inbound event store)]
    verify{Signature, replay,<br/>sender and correlation checks}
    scan[Attachment quarantine<br/>and malware scan]
    classify[Classification and extraction]
    review{Human review}
    action[Stock proposal, RFQ,<br/>or follow-up]

    draft --> policy --> approve --> outbox --> worker --> provider
    provider --> webhook --> inbox --> verify
    verify --> scan --> classify --> review --> action
    worker -->|uncertain result| inbox
```

Provider message IDs and idempotency keys are unique. An uncertain provider response becomes a reconciliation state, not an automatic resend. Webhooks are persisted before processing and can be safely replayed.

## 9. Target security architecture

| Boundary | Required control |
|---|---|
| Browser/API | Central RBAC/ABAC, CSRF/Origin enforcement, rate limiting, secure cookies, request IDs |
| Admin actions | Step-up authentication for live-send, policy changes, and quote authorization |
| Service-to-service | Short-lived workload identity, mTLS or signed tokens, least privilege |
| Scraper egress | Network isolation, DNS/redirect checks, per-domain limits, content sandbox |
| Files | Quarantine, MIME verification, decompression limits, malware scan, signed access |
| AI | Approved workload/key, redaction, prompt-injection boundary, schema validation, usage ledger |
| Database | Per-service roles, encryption, backups, PITR, migration lock and row-level audit |
| Secrets | External secrets manager, rotation and no browser exposure |
| Buyer-facing output | Explicit projection excluding supplier identity, costs and margin |
| Audit | Append-only records exported to protected storage with alerting |

Policy evaluation should be default-deny for unregistered high-risk actions. Each decision binds an explicit policy version and evidence set.

## 10. Target deployment

```mermaid
flowchart TB
    edge[CDN / WAF / TLS]
    web[Stateless web replicas]
    api[Domain API replicas]
    workers[Autoscaled worker pools]
    queue[(Durable queue)]
    pg[(Managed PostgreSQL<br/>primary and backups)]
    obj[(Versioned object storage)]
    obs[Logs, metrics, traces and alerts]

    edge --> web --> api
    api --> queue
    queue --> workers
    api --> pg
    workers --> pg
    api --> obj
    workers --> obj
    web -. telemetry .-> obs
    api -. telemetry .-> obs
    workers -. telemetry .-> obs
```

Environments must use separate databases, object stores, provider credentials, sender domains, and quotas. Readiness should verify migrations and critical dependencies; liveness should not depend on third-party availability.

## 11. Observability and operations

Every request and job should carry a correlation ID across web, API, queue, worker, provider call, database audit, and user-visible activity. Minimum operational signals:

- API latency/error rate by route and role.
- Queue depth, oldest-job age, attempts, leases, dead letters, and cancellation latency.
- Search calls, cache hit rate, quota remaining, pages fetched, safety rejections, and extraction yield.
- AI calls, model/schema version, token/cost budget, validation failures, and human override rate.
- Email drafts awaiting approval, send attempts, uncertain results, webhook lag, bounces, and correlation failures.
- Offer freshness, match invalidations, quote expiry, blocked margin decisions, and policy denials.
- Database pool/lock pressure, migration status, backup age, restore-test outcome, and object scan status.

Operational runbooks must cover provider outage, quota exhaustion, queue backlog, compromised credential, malicious file, failed migration, database recovery, uncertain email result, stale inventory, and scraper legal/policy complaints.

## 12. Migration from current to target

```mermaid
flowchart LR
    p0[Phase 0<br/>stabilize and measure]
    p1[Phase 1<br/>unify boundaries]
    p2[Phase 2<br/>PostgreSQL and objects]
    p3[Phase 3<br/>durable workflows]
    p4[Phase 4<br/>isolated workers]
    p5[Phase 5<br/>production hardening]

    p0 --> p1 --> p2 --> p3 --> p4 --> p5
```

### Phase 0 — stabilize the as-built system

- Add Export Quotes migration to the canonical startup/migration path.
- Add Supplier Portal migration to the same canonical startup/migration path.
- Define and test one authorization/Origin matrix.
- Resolve the search reserve/limit conflict and document all active flags.
- Pick one canonical RFQ intake contract and one matching dispatch mechanism.
- Add correlation IDs, structured logs, job metrics, backup verification, and restore drills.
- Keep one backend coordinator and persistent storage while these controls are proven.

### Phase 1 — establish module boundaries

- Centralize session, role, Origin, database, provider, and audit helpers.
- Stop new direct cross-agent storage imports; introduce domain interfaces.
- Introduce explicit state-machine definitions and uniform job attempts.
- Implement transactional outbox records for cross-domain notifications.

### Phase 2 — migrate persistence

- Inventory and reconcile all schema sources and inline migrations.
- Move uploaded originals/evidence/attachments to versioned object storage.
- Create PostgreSQL schemas and repeatable migrations.
- Perform dual-read comparison, controlled cutover, integrity checks, and rollback rehearsal.
- Remove direct Next.js domain-table writes after the API paths are proven.

### Phase 3 — durable workflows

- Move long-running jobs, schedules, timers, retries, and cancellations to a durable queue/workflow layer.
- Add leases, heartbeats, attempt caps, dead letters, replay tooling, and idempotency keys.
- Preserve operator-visible progress and audit history.

### Phase 4 — isolate workload workers

- Run scraper, document, AI, and communication workers with independent scaling and network permissions.
- Add egress isolation and attachment quarantine/malware scanning.
- Introduce provider circuit breakers, quota reservation, and reconciliation workflows.

### Phase 5 — production hardening

- High availability, autoscaling, disaster recovery, secrets rotation, SLOs and alerts.
- Controlled staging runs with approved real evidence and providers.
- Security review, data-retention approval, privacy review, and commercial sign-off.

## 13. Current-to-target mapping

| Current implementation | Target destination | Priority |
|---|---|---|
| Shared SQLite file | PostgreSQL system of record with owned schemas | High before horizontal scale |
| Local uploads/attachments | Versioned object storage with quarantine | High |
| Polling loops and route tasks | Durable workflow/queue execution | High |
| Discovery safe-fetch helpers | Isolated shared research platform | High |
| Duplicated auth guards | Central identity and policy middleware | Critical |
| Agent-to-agent storage imports | Domain interfaces/events/read models | Medium |
| Inline/distributed migrations | One migration authority and CI verification | Critical |
| Local/mock and Resend paths | Unified communication service/outbox | High |
| Gemini gateway and workload flags | Central AI gateway, schemas, budget and audit | Medium |
| Operations default-allow gaps | Registered action catalog and default-deny | Critical |
| Browser scripts and pytest evidence | Layered CI, contract, migration, security and E2E suites | High |

## 14. Production acceptance gates

The target design is ready for commercial activation only when:

1. Fresh installation and upgrade migrations are repeatable and reversible.
2. Backup restoration is demonstrated with integrity checks.
3. Every scheduled/live provider action has explicit authorization and budget.
4. Scraper SSRF, redirect, size, robots, cancellation, quota, and prompt-injection tests pass.
5. Attachments are quarantined and scanned before parsing or download.
6. Duplicate jobs and webhooks are harmless under retries and concurrent workers.
7. Supplier identities, costs, and margins cannot enter buyer-facing projections.
8. Quotes bind exact offer, stock, freight, FX, policy, and approval versions.
9. Email uncertain-result reconciliation is tested without duplicate sends.
10. Data retention, privacy, security, commercial, and operational owners sign off.
11. Dashboards and alerts expose job health, provider health, stale data, and approval backlogs.
12. A controlled end-to-end staging transaction survives process restarts and provider failure injection.

