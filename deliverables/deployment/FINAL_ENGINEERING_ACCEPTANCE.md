# Final engineering acceptance

## Candidate and verdict

Ready for deployment-team review. Stage and production deployment require environment-specific sign-off. Autonomous external operations remain disabled.

The engineering pass closes the identified generic-draft indicator bypass in the standalone backend and exercises one controlled lifecycle across all ten agents. Policy coverage and process interruption evidence apply to the paths listed below. Some direct database and legacy configuration paths remain outside the shared guard, and production-topology inventory recovery remains an open drill.

## Code changes and commercial authorization

- **drafts.py and Operations API** classify linked RFQ, quotation, allocation, shortlist and offer entities, commercial language, explicit prices, and commercial filenames. They inspect verified TXT and CSV content. Opaque files require binding because the server cannot establish what they contain. Plain ordinary correspondence continues through normal approval. A false positive can require routing to an Admin for correction. This is a conservative deterministic classifier, with limits for obfuscated or otherwise unrecognized free text.
- The draft request, approval and outbound reservation paths all check current binding and exact draft hash. Existing approval and send-claim ledgers capture the sender, recipients, subject, body, attachment versions, pricing evaluation and policy. The attachment bytes are verified before a claim. Exact retries return existing claim state. The stock supplier correspondence adapter refuses recognizable priced offers in live mode so they use the quote workflow.
- The isolated regression checks unlabelled amounts, commercial subject text, shortlist relationships and a CSV with pricing data. Existing and joined tests also cover actor role, quote revision, recipient changes, corrupt attachments, policy changes and no blind resend. No real provider transport was used. Next console proxies delegate to these same backend services.

## Policy entry points

| Domain | Entry points and authoritative checks | Scope or exception |
|---|---|---|
| Supplier Discovery | Admin manual research, provider checks, lead reviews, schedule save/resume/pause; scheduler tick | Schedule enablement checks the active Admin and configuration rule in the shared save boundary. Pause remains available. Queued research and provider controls retain their own native guards. |
| Supplier Qualification | Admin lead evaluation, review, market evidence, automation; LangGraph and background worker | Review uses versioned action rule before writing and automation enablement uses configuration rule. The graph produces evidence and findings. Independent supplier identity and manual review govern downstream eligibility. |
| Catalog Intake | Upload, URL ingest, extraction graph, cancel/reprocess, row edits, bulk review and publish | Shared publish validates the full row selection and enforces the action rule before the first publication write. Controls enablement is guarded. Job recovery and graph extraction produce review data. |
| Stock Monitor | Requests, dispatch, signed webhook, simulation, quarantine release, attachments, process/retry, follow-ups, proposal decisions, retention | Shared inventory approval uses a versioned gate after source and baseline validation. Dispatch validates current draft/contact, quota and explicit approval before its durable claim. Webhooks store evidence and delivery status. They do not approve stock. Active monitoring settings and supplier policy enablement are guarded. |
| Buyer Discovery | Admin preview/research, lead review and linkage, schedule settings/pause/resume; job worker | Scheduled enablement and settings checks are gated. Native research and linking controls remain. Candidate status is distinct from RFQ or quote approval. |
| RFQ Triage | Intake, upload, correction, decision, manual state, buyer link, clarification/reply, recovery | The shared transition enforces progression, including upload start. Internal completion steps continue from authorized upload or already-gated clarification and reply transactions. Extraction decisions have their own rule check. Clarification export is local only. |
| Buyer Intent | Enqueue, reviewed-RFQ handoff, analysis graph and worker, reviews, priority and follow-up, retry, settings | Settings use the shared configuration rule. Scoped access, evidence, native review and handoff rules remain. Intent never approves inventory, releases quotes, or sends mail. |
| Buyer Matching | Import/manual entry, requirement review, enqueue, retry, worker claim/completion, candidate reviews, shortlist and settings | Requirement decision and shortlist approval are guarded. Worker actor role and current policy are rechecked before evaluating and before storing graph results. Failure becomes inspectable instead of producing protected results. Reconciliation only invalidates stale results. |
| Operations | Pricing policy, evaluate, exception review, authorize, bind, compliance review and scan | Existing immediate transactions bind quote evidence to exact policy and draft. Pricing configuration is guarded. Compliance configuration remains Admin-only to preserve a policy recovery path. |
| Email Operations | Create/edit/discard, upload/replacement/removal, approval request/review/send, Outbox, startup recovery | Shared content gate validates each release path. Existing send claims prevent duplicate submissions. Startup recovery records an audit entry when an abandoned reservation becomes uncertain. |
| Next console and legacy mutations | Discovery, catalog, stock, Buyer and Operations proxies; legacy vendor/buyer administration, uploads, pricing/freight, users, and sendouts server actions | Proxies delegate to FastAPI. Legacy sendouts create local outbox files. Legacy direct SQLite management still uses separate authorization, and its full migration to shared policy is a staging blocker. Generated inventory remains excluded from verified matching. |

Inventory and policy histories use existing tables. This pass adds no schema or dependencies. The table enumerates the audited families. Per-watch stock settings, agent review overrides and legacy direct writes still need exhaustive alternate-entry acceptance.

## Joined workflow and trace

The isolated joined test uses root fixture trace **OPS-LIFECYCLE**. Supplier Discovery stores two source-backed candidates through its ingestion service. Actual qualification graphs evaluate them with controlled independent research evidence. Admin review, catalog upload/extraction/publication, stock enquiry, explicit draft dispatch to the mock outbox, and signed webhook receipt use their real application code. A mocked receiving adapter supplies authenticated sender evidence. Actual stock extraction and explicit approval produce the inventory.

Buyer Discovery stores a controlled source and Admin links it to the same buyer master used for RFQ intake. The real RFQ upload, correction, review and ready-for-matching transitions run, followed by the Buyer Intent handoff and duplicate replay, requirement import, matching, and shortlist approval. Pricing evaluates both offers, Policy Guard checks quote authorization and binding, and one controlled provider submission produces a persisted Provider Accepted Outbox entry. Evidence links are tested via supplier lead and qualification IDs, catalog import and published row IDs, signed webhook IDs, stock proposals, linked buyer, RFQ source ID, intent event ID, requirement and matching job, shortlist ID and pricing/binding and send-claim records. The fixture uses parent/child references and trace-tagged sources rather than a single global event field.

## Restart exercise

Subprocess tests kill a real matching execution at the boundary after the durable Running claim and before graph completion. A new process runs recovery. An explicit retry and a further process complete the job. The duplicate execution after completion retains the same candidate count and records. Separate subprocess execution exits after the durable email send claim and before provider acknowledgement. Recovery moves the abandoned claim to Submission Outcome Unknown, retains one attempt, and the repeat action returns that record. The stale timestamp is advanced in the isolated fixture to avoid waiting for the production grace window.

The tests interrupt matching immediately before claim, after the durable claim and after completion before the caller receives an acknowledgement. The email test exits before reservation and again after reservation. Stock approval replay retains a single inventory event per proposal in the joined test. A cross-process inventory-publication crash drill, simultaneous worker recovery under production topology and live provider reconciliation remain open.

## Dependency warning review

| Warning | Risk and follow-up |
|---|---|
| LangGraph checkpoint JSON serializer pending change | A future default for allowed objects can change serialization compatibility. Pin the present dependency and test checkpoint round-trips before upgrades. |
| google.auth Python 3.9 end of life | Runtime is outside normal upstream support. Provider compatibility and security maintenance are staging concerns. |
| google.oauth2 Python 3.9 end of life | Same runtime risk in OAuth credential handling. Validate the deployed Python baseline and mocked adapter compatibility together. |
| Starlette TestClient per-request cookies deprecation | Test harness compatibility risk. Move remaining tests to client-scoped cookies before upgrading Starlette. |

## External and staging prerequisites

Deployment requires a supported runtime, independent staging database and private file storage, backup and restore exercise, reviewed role and provider authorization, worker coordination, signed webhook and DNS checks, operational alerting and reconciliation ownership. Live Resend, paid Gemini and SerpApi acceptance require separate authorization. Local controlled runs do not establish those prerequisites.

## Changed implementation files

- Backend stock: supplier_stock_monitor/drafts.py, communications.py, workflow.py and api.py.
- Backend policy and buyer workflow: operations/api.py, buyer_matching/{api,service}.py, buyer_rfq/{api,review}.py, buyer_intent/api.py and buyer_discovery/management.py.
- Backend supplier and configuration: supplier_catalog_intake/{api,workflow}.py, supplier_qualification/api.py and supplier_discovery/scheduling.py.
- Frontend admin controls: frontend/components/console/OperationsDashboard.tsx.
- Automated evidence: backend/tests/test_operations.py and the existing authenticated Chromium runner.

### Legacy boundary details

The direct server actions in the Next console vendor, buyer, upload, pricing/freight and user pages write SQLite without calling the Python action boundary. A proxy-only check would split policy and business commits across transactions. To cover these paths consistently, move the protected legacy mutations behind a shared transactional service while preserving their approval, inventory and outbox semantics. Until then, scope staging users and automation to the reviewed agent APIs.

## Recorded quality and canonical results

- Full backend suite recorded 390 passing tests and four dependency warnings. The final focused Operations and Email suite passed all 11 tests, including the successful joined mock Outbox state, quote bypass negatives, composed-transaction rollback and expanded subprocess boundaries.
- Python compilation, direct TypeScript, ESLint and the Next.js production build passed. Authenticated Chromium verified all ten agent dashboards and Email Operations, 63 dashboard interactions, 25 screenshots, and safe negative POST checks through the Stock and Operations proxies. The browser runs used the canonical localhost services.
- A WAL-consistent pre-work backup verified all 98 tables. The final manifest exactly matched original table counts and fingerprints, key IDs, schedules and schema. SQLite integrity returned ok and foreign-key checks found zero violations. Both existing email approval rows and the two Operations policy and audit rows were preserved. The canonical store still has zero send attempts and zero Operations evaluations.
- Supplier Discovery remains enabled in saved configuration at 172800 seconds and Buyer Discovery remains disabled. Both runtime schedulers are paused in recovery mode. This acceptance started no live research, paid AI requests or external mail.
- Browser evidence is under browser/results.json. Screenshots stay local because they may include private console information.

## Final release candidate

The protected legacy vendor, buyer, contact, activity, pricing/freight and user actions now use authoritative FastAPI transactions. The old direct upload publisher is retired in favor of Catalog Intake. The isolated cross-process inventory drill covers catalog rollbacks, proposal retry and matching invalidation. See FINAL_RELEASE_CANDIDATE.md for the mutation and recovery inventory.
