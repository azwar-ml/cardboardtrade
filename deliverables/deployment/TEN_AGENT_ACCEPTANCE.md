# Ten-agent acceptance

## 2026-11-23 Email/RFQ closure update

All ten authenticated dashboard routes returned 200 and rendered their real dashboard headings after the recovery restart. Email Operations now has nine working sections backed by `/api/v1/stock/email-workspace`, plus the existing guarded draft APIs. Browser acceptance exercised search, filters, a rejected validation submission, preview, quarantine, RFQ queue, settings, controlled backend failure recovery and mobile layout without creating a draft, RFQ, approval or message. The full backend result is 402 passed; TypeScript, ESLint and the production build pass. See `EMAIL_RFQ_WORKSPACE_HANDOFF.md` and `browser-email-rfq/`.

Dashboard IDs below are under /console/admin/agents. API prefixes are under /api/v1. The Chromium evidence shows authenticated page and API access, safe dashboard navigation and selected SQLite comparisons. Backend tests exercise controlled data and mocked providers. See RELEASE_READINESS.md for the final runtime outcome.

| Agent / dashboard ID | API | Business logic, persistence and validation checked | Integration and tests | Browser and live-provider limits |
|---|---|---|---|---|
| Supplier Discovery / supplier-discovery | /discovery | 13 candidates and 7 completed jobs. Existing tests cover budgets, robots and source safeguards, deduplication, retries and reviews. | Discovery and scheduling suite. Qualification receives source-linked leads. | Chromium dashboard and tabs. No provider research run. |
| Supplier Qualification / supplier-qualification | /qualification | 18 evaluation jobs with 32 evidence rows. Decision, identity and review guard tests. | Qualification and supplier ecosystem tests. Catalog eligibility depends on reviewed identity. | Chromium tabs. No decisions or Gemini calls made on canonical records. |
| Supplier Catalog Intake / supplier-catalog | /catalog | 1 pending import, 53 rows, zero publications. Tests cover CSV/XLSX/PDF, provenance and review. | Catalog and matching suites. Matching checks publication, supplier and source identities. | Chromium navigation and extracted count comparison. No canonical publication. |
| Supplier Stock Monitor / supplier-stock | /stock and /stock-hooks/resend | 1 quarantined inbound message, zero monitoring policies or approved stock changes. Existing tests cover draft, webhook, attachment and change workflows. | Stock and Resend fixtures. Matching now rejects mismatched and quarantined stock evidence. | Chromium tabs. No live request, reply or stock confirmation. |
| Buyer Discovery / buyer-discovery | /buyer-discovery | Innovative Biscuits and Mayfair persisted with source evidence. Disabled schedule. | Discovery, candidate and scheduler tests. Reviewed identity handoff remains separate from intent. | Chromium navigation and candidate count comparison. No paid research. |
| Buyer RFQ Triage / buyer-rfq | /buyer-rfq | 1 closed RFQ. Tests cover intake, extraction, corrections and lifecycle. | RFQ fixture tests feed eligible sources to intent and matching. | Chromium navigation and SQL count. No live RFQ generated. |
| Buyer Intent Signals / buyer-intent | /buyer-intent | Zero canonical assessments. Deterministic rules, optional adapter, provenance and review covered in fixtures. | Buyer Intent suite covers source changes, stale results and follow-up recommendations. | Chromium tabs. No paid Gemini use. |
| Buyer Match Assistant / buyer-matching | /buyer-matching | NO_VERIFIED_INVENTORY accurately excludes 189 legacy items. Matching suite covers hard constraints, allocations, idempotent audit and invalidation. | Approved shortlist can be referenced by pricing. Canonical shortlists are empty. | Chromium tabs and inventory comparison. No commercial commitments. |
| Pricing & Margin Guard / ops-pricing | /operations/pricing | Internal Decimal cost, FX, unit/MOQ, validity, margin and markup evaluation, exceptions, policy versions and Admin review. | Fixture tests verify calculations, role checks, replay and persistence. Declared-quote email binding is implemented. Generic draft classification and anomaly baselining remain open. | Canonical instance has an existing Admin policy and no verified offers. No genuine quote evidence. |
| Policy & Data Guard / ops-compliance | /operations/compliance | Internal versioned catalog and quarantine scans, review decisions and audit. | Fixture tests verify role checks, policy version changes, blocked approvals, quarantine and replay. Primary transaction gates are implemented. Alternative paths and retention controls remain open. | Canonical instance has an existing Admin policy. No live provider interaction. |

Email Operations was checked separately at /console/admin/email-operations, /api/v1/stock and /api/v1/stock/email-workspace. Canonical history contains 3 drafts, 7 revisions, 2 attachments, 2 approval rows, 5 approval audit rows, 1 quarantined inbound message, 1 historical delivery event and 0 send attempts. Mock transport suites cover provider acceptance, signed events, attachment validation, revision binding and replay. Deterministic CSV/XLSX/PDF/DOCX/TXT RFQ processing is review-gated. No external send was attempted.

The read-only browser pass does not exercise every filter, evidence link, validation form, pagination boundary or review. Fixture data remains outside the canonical database.

## Guarded quote authorization check

The isolated Operations test exercises the actual pricing and compliance endpoints with an approved sourcing shortlist. It verifies Admin-only access, explicit policy setup, recorded denial, exact retry deduplication, revalidation after a stock change and policy blocking. A low-margin evaluation returns Needs Review until the pricing review is approved. A direct review of the derived guard record cannot bypass that prerequisite. The restarted canonical backend exposes the typed endpoint in OpenAPI. That browser pass was read-only. The final integration pass documents the current canonical policies.

## Final integration pass

| Gap | Verified scope | Remaining coverage |
|---|---|---|
| Multi-allocation pricing | Approved two-offer shortlist, exact line quantities, consolidated Decimal landed cost, duplicate allocations and inconsistent quote currency | Existing sourcing compatibility policy keeps mixed supplier currencies out of the same shortlist |
| Exact commercial email binding | Declared-quote requirement, exact binding replay, subject revision and attachment revision invalidation, changed recipient and corrupt attachment checks, policy change and new approval, mocked uncertain outcome without resend | Mandatory classification of commercial content entered as an ordinary unmarked draft |
| Policy enforcement | Versioned action rules added to the specified primary backend actions. Joined fixture exercises RFQ and matching review, blocked shortlist decisions and blocked outbound dispatch. Existing tests cover each agent's local eligibility checks | Complete gate-specific coverage of every lifecycle transition and autonomous worker path |
| Joined workflow | Actual RFQ intake, CSV processing, buyer link, review, repeated Intent handoff, matching import and execution, shortlist, pricing, policy, exact email binding and provider uncertainty | Supplier evidence is seeded in the joined fixture. A single lifecycle that runs both discovery agents and all upstream supplier workflows remains open |
| Recovery | Canonical recovery-mode startup and full browser reload; fixtures reinitialize schema and verify durable uncertain submission state | In-flight multi-process interruption and provider reconciliation drill |

## Release-blocker closure

The final engineering report supersedes the previous integration limits. The joined fixture now uses the discovery ingestion services for both sides, an actual qualification graph with controlled independent evidence, catalog publication, signed stock intake, real RFQ and matching workflows, and the approved quote-to-email path. Two child processes were deliberately interrupted at matching and send boundaries. See FINAL_ENGINEERING_ACCEPTANCE.md for exact timings, evidence and remaining scope.

## Release candidate inventory recovery

The isolated inventory drill used the existing joined supplier fixture services and terminated real approval and reconciliation processes. It checked catalog and stock transaction rollback, one committed approval audit and event, durable unprocessed events, and one downstream invalidation after recovery. The ten-agent joined fixture remains part of the backend regression suite. See FINAL_RELEASE_CANDIDATE.md.
