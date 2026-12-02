# Issue matrix

## Email/RFQ workspace closure

| Component | Defect | Severity | Resolution | Verification |
|---|---|---:|---|---|
| Email Operations | The console exposed only a partial overview/draft experience rather than the required nine-section operations workspace | High | Added backend-connected Overview, Inbox, Compose, Drafts, Outbox, Sent, Quarantine, RFQ Processing, and Settings/Health sections | Authenticated desktop/mobile Chromium and API-to-SQL assertions |
| Inbox | No unified persisted search, filter, pagination, read/classification state, safe detail or conversation/audit view | High | Added typed workspace message APIs and safe plain-text detail; provider HTML and secrets are not returned | Workspace tests plus browser search/filter and safe detail assertions |
| RFQ email intake | Email correspondence was not bridged idempotently to Buyer RFQ; DOCX/TXT were unsupported | High | Added explicit trusted-inbound handoff, review-required persistence, source hashes/evidence, and bounded DOCX/TXT parsers | Extraction, handoff, quarantine and replay tests |
| Draft operations | Draft copies were unavailable and pending approval records were absent from Outbox | Medium | Added transaction-safe, revision-checked duplication and approval-state Outbox filters | Draft lifecycle tests and browser tab acceptance |
| Data preservation | The workspace migration lacked a purpose-built original-row comparison mode | Critical | Added WAL-backup comparison for the two expected tables and one index | 98/98 original table signatures unchanged before and after two restarts |

## Prior issue history

| Agent or component | Feature | Defect | Severity | Root cause | Files changed | Regression coverage | Browser verification | Status |
|---|---|---|---|---|---|---|---|---|
| Buyer Match Assistant | Shortlist retries | Replayed create wrote a second audit event for the same proposal | Medium | Audit insert ran regardless of deduplicated insert result | backend/agents/buyer_matching/api.py | Repeated save and checked audit unchanged | Dashboard read-only. Mutation exercised in isolated SQLite. | Fixed |
| Buyer Match Assistant | Source eligibility | A mismatched catalog import or stock message could qualify. Quarantine was not explicitly excluded in matching. | High | Lookup verified presence and approval but omitted matching supplier and message status | backend/agents/buyer_matching/inventory.py | Cross-vendor and quarantine test | Canonical NO_VERIFIED_INVENTORY checked. Positive and adversarial business cases use fixtures. | Fixed |
| Buyer Discovery and RFQ Triage | Backend readiness | Registry advertised active dashboard implementations as Demo | Low | Missing registry branches | backend/main.py | Registry regression assertions | Authenticated dashboard read | Fixed |
| Shared health | Runtime metadata | Health reported four agents and a static email mode | Medium | Hard-coded description had drifted from runtime | backend/main.py | Health/runtime read and full suite | Browser exercises the proxy routes | Fixed |
| AI Control Center | Readiness | Static labels could show readiness when prerequisites were unavailable | Medium | Several cards ignored their endpoint summaries | frontend/components/console/AgentOverview.tsx | TypeScript and browser readiness checks | Card counts, links and health-derived status verified | Fixed |
| Public research acceptance script | ESLint | The reserved module binding triggered ESLint | Low | Variable naming conflicted with Next.js ESLint rule | frontend/scripts/public-company-research-acceptance.mjs | ESLint | Not applicable | Fixed |
| Email Operations | Data handling | Private test recipient was embedded in a client component | High | A local verification panel contained a hard-coded address | frontend/components/console/EmailOperationsDashboard.tsx | Production build and bundle inspection | Outbound panel shows runtime readiness | Fixed |
| Pricing | Commercial release | Evaluation is not bound to a commercial quote release or exact email revision | High | Existing outbound workflow has no structured quote reference | Operations files | Controlled evaluations pass. Release-chain test outstanding. | No external action authorized | Open |
| Compliance | Platform-wide enforcement | Configurable rules cover catalog and quarantine scans only | High | Versioned scanner is not wired into all existing transaction paths | Operations files | Scanner and existing agent controls tested separately | Dashboard acceptance only | Open |

## Final integration pass

| Component | Defect | Resolution |
|---|---|---|
| Pricing | A complete approved shortlist with more than one allocation could not be priced and authorized as a single quote | Fixed for common quote currency and the shortlist's existing compatibility rules. Reconcile all quantities before calculating consolidated totals. |
| Email Operations | Commercial quote approval was disconnected from the exact email snapshot | Fixed for declared or bound quote drafts. Persist the digest and policy version, invalidate approvals on rebinding, and revalidate at send reservation. Generic free-text draft classification remains open. |
| Policy & Data Guard | Configured action rules were absent from the primary business transactions | Versioned action gates added to the named entry points. Existing agent provenance, eligibility and authorization checks continue to govern valid actions. Coverage of alternative and autonomous paths remains open. |
| Integration | Previous acceptance joined only selected supplier, buyer or email stages | Added RFQ through draft and simulated uncertain send fixture. Supplier evidence setup, both Discovery workflows and a single shared cross-agent correlation trail remain open for unified acceptance. |

## Release-blocker closure

| Defect | Outcome |
|---|---|
| Generic commercial draft could enter normal approval | Server-side classification now requires a current quote binding on recognized commercial indicators and opaque attachments. Negative cases include direct API calls and an existing approved unlabelled commercial message. |
| Alternate service and worker entry points could miss policy reevaluation | Shared publication, stock approval, RFQ progression and matching execution enforce the guard. Rejected composed transactions roll back business writes before recording the denial. Legacy direct writes and exhaustive alternate-entry testing remain open. |
| Joined fixture started from seeded inventory | Both supplier offers now pass Discovery evidence persistence, qualification, catalog review, signed stock receipt, and stock approval. Buyer Discovery and the buyer RFQ flow participate in the same controlled run. |
| Real process exits had not been exercised | Matching and email claim interruption tests now run actual service subprocesses. Inventory crash recovery and production multi-process reconciliation remain open. |

## Final two engineering blockers

| Issue | Resolution and boundary |
|---|---|
| Direct business and administrative writes in the legacy console | Vendor, buyer, contact, activity, settings and account actions now call guarded FastAPI services. Legacy direct publication and vendor auto-activation are retired. Public pending intake, initialization, and local sendout preview bookkeeping are documented in the inventory. |
| Inventory approval and invalidation interruption | Actual isolated subprocesses exited before, during and after publication and during downstream invalidation. Reconciliation serializes the stale-state decision and acknowledgement. Evidence and limits are in FINAL_RELEASE_CANDIDATE.md. |
