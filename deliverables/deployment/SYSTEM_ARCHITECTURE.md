# System architecture

## Phase A — single host

```mermaid
flowchart LR
    Browser -->|HTTPS| Proxy
    Proxy -->|loopback 3000| Next
    Next -->|private network 8000| API
    Next --> Data[(SQLite and private files on local disk)]
    API --> Data
    Workers --> Data
    Workers -->|authorized only| Providers[Gemini, search and Resend]
    Operator -->|explicit archive| Cloudinary
```

Next.js serves the public site, staff console and private buyer/supplier portals.
FastAPI handles the agents, sessions, document review, quotations and workflow
transitions. A migration service runs first. API and worker services share the
same local SQLite volume. The trade worker handles catalog, stock and matching.
The optional research worker handles discovery, qualification and buyer intent.
Human reviews govern publication, outreach, quotes and commercial decisions.
Resend inbound requires an explicitly configured restricted HTTPS path and
signature verification. Local file downloads continue through authorized app routes.

## Phase B — proposed

Server 1 owns the web app, trade operations and the authoritative SQLite database.
Server 2 runs bounded research against approved public sources. Server 3 performs
AI and background computation. Dedicated authenticated APIs must exchange
versioned requests, job leases, acknowledgments, evidence and bounded file
references. Use TLS, short-lived service credentials, narrow permissions,
idempotency keys and expiring job claims. Verify retries, clock skew, worker
replacement and authorization before moving workers. Never mount SQLite through
NFS or SMB or distribute writable replicas. Measure load and contention before
proposing a database migration. This phase remains a design.
