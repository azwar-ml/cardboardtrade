# Email & RFQ Operations workspace handoff

## Outcome

The existing Email Operations implementation is now a backend-connected nine-section workspace: Overview, Inbox, Compose, Drafts, Outbox, Sent, Quarantine & Review, RFQ Processing, and Settings & Health. It reuses the existing FastAPI authentication, Resend adapters, immutable draft approvals, Policy Guard, Buyer RFQ storage, audit services, and canonical SQLite database. It creates no independent AI service and makes no implicit Gemini request.

Local acceptance on 2026-11-23 passed in recovery mode. No external email, paid search, Gemini request, provider attachment fetch, approval, quarantine release, or scheduler execution occurred.

## Implementation

- `/api/v1/stock/email-workspace/overview` returns persisted KPIs, safe configuration states, and recent audit activity without returning secrets.
- `/messages` provides server-side search, filters, sorting, date bounds, read state, classification, and pagination.
- `/messages/{id}` returns sanitized plain-text content, stored attachment metadata, conversation history, quarantine evidence, and audit history. Provider HTML is not returned.
- `/messages/{id}/read`, `/classify`, `/draft`, and `/rfq` implement explicit operator actions. Quarantined and outgoing messages cannot enter RFQ processing.
- `/rfqs` and `/rfqs/{id}/reply-draft` bridge trusted inbound correspondence to the existing Buyer RFQ workflow. Reply generation requires an approved extraction and creates a draft only; it makes no commercial commitment.
- CSV, XLSX, PDF, DOCX, and UTF-8 TXT use bounded deterministic extraction. Evidence locations and SHA-256 source references are retained. Every extraction requires human review.
- Draft duplication is revision-checked and transaction-safe. It copies recipients, immutable attachment bytes and revision history without carrying approval state.
- Outbox now includes pre-send approval states as well as submission results. Sent is the Provider Accepted view.
- The existing exact-revision approval, attachment-integrity, Pricing Guard binding, Policy Guard revalidation, idempotent send attempt, and uncertain-outcome protections remain the only live-send path.

## Additive database migration

Two empty tables and one index were added:

- `email_message_state`: per-message read and deterministic classification state.
- `email_rfq_processing`: idempotent message-to-RFQ processing state and errors.
- `email_rfq_processing_status`: queue/status lookup index.

No existing table was altered. The rollback constraint is to leave these additive objects in place until deployment confirms no code depends on them; do not drop them in a production rollback. Older application builds ignore them.

## Canonical preservation proof

- Pre-work WAL-consistent backup: `.tmp/email-rfq-baseline-20261123/trade.db`.
- Pre-work manifest: `.tmp/email-rfq-baseline-20261123/baseline.json`.
- Baseline: 98 tables, `PRAGMA integrity_check = ok`, no foreign-key violations.
- Final comparison: all 98 original table counts and whole-row SHA-256 signatures unchanged.
- Final additions: two empty workspace tables and one index only.
- Existing email/RFQ records retained: 1 stock message (quarantined), 3 drafts, 7 draft revisions, 2 attachments and byte objects, 2 recipient rows, 2 approvals, 5 approval-audit rows, 0 send attempts, 1 RFQ, and 3 RFQ events.
- Supplier Discovery remains enabled at 172800 seconds with saved next due time `2026-11-25T09:30:07.744Z`; Buyer Discovery remains disabled at 172800 seconds with no next due time.

Reproduce the final check:

```powershell
backend\.venv\Scripts\python.exe scripts\verify-business-integrity.py .tmp\email-rfq-baseline-20261123\baseline.json --compare-email-workspace-migration .tmp\email-rfq-baseline-20261123\trade.db
```

## Verification

- Full backend suite: 402 passed, 4 dependency/deprecation warnings, 0 failed.
- Email/RFQ targeted suite: 84 passed, 3 dependency warnings, 0 failed.
- Python compilation: application sources passed. A deliberately broad initial compile included Crawlee's installed cookiecutter templates and reported their non-Python template syntax; the scoped application compilation passed.
- Direct TypeScript: passed.
- Full ESLint: passed.
- Next.js 16.4.6 production build: passed.
- Anonymous workspace API: 401.
- Restart acceptance: two recovery-mode restarts passed; backend and frontend reloaded the same canonical database; discovery, buyer, intent, and matching workers remained stopped.

Authenticated Chromium verified all ten agent routes and Email Operations. Workspace interactions covered inbox/RFQ search and empty states, all nine tabs, a rejected invalid-recipient draft submission (HTTP 422 with no row inserted), preview, outbox/sent views, quarantine, health states, mobile overflow, and controlled 503 recovery. Canonical messages, drafts, approvals, and RFQs had unchanged counts after the browser run.

Screenshots are under `deliverables/deployment/browser-email-rfq/`: `01-overview.png`, `02-inbox-search.png`, `03-compose-validation.png`, `04-quarantine.png`, `05-rfq-queue.png`, `06-settings-health.png`, and `07-mobile.png`.

## Operational boundaries

- Resend key and webhook secret are configured, but credential values are not exposed.
- Sender-domain verification is not established in this local acceptance.
- Inbound provider processing and live outbound are disabled.
- Gemini remains optional and was not invoked; deterministic operation remains functional.
- The canonical RFQ is closed and was not reactivated. The quarantined message was not released or processed.
- Genuine provider delivery, inbound receipt, eligible live RFQ extraction, and external attachment retrieval remain untested external prerequisites.

## Release verdict

Ready for deployment-team review. Hold staging until sender-domain/webhook configuration, staging storage and retention controls, and an authorized provider acceptance drill pass. Hold production and unsupervised external operations until staging sign-off, supported Python runtime upgrade, monitoring/incident procedures, and separately authorized live Resend acceptance are complete.
