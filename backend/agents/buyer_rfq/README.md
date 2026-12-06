# Buyer RFQ

> Takes in buyer requests for quotation, reads attached files, and lets an admin check and approve the requirements before matching.
> Last verified against code: 2026-12-02

## What it does
An RFQ is a buyer's request for a quote. This module creates a record for each RFQ (from a website enquiry, a typed entry, or an email). An admin uploads the buyer's file (CSV, Excel or text-based PDF). The module reads the file with fixed rules, not AI, and makes a draft list of line items. The admin fixes mistakes, approves or rejects the draft, asks the buyer questions if needed, and moves the RFQ to "Ready for Matching".

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes, the admin guard, file upload, corrections, clarifications |
| `extraction.py` | Safe file check and draft extraction (calls the shared catalog parser) |
| `review.py` | Workflow states, state changes, correction history, approval checks |
| `storage.py` | Database setup, restart recovery, creating RFQ records, saving extractions |
| `schema.sql` | Table definitions |

## API routes
Prefix: `/api/v1/buyer-rfq`. Guard: `admin` (any signed-in user can read with GET; changes need the admin role).
| Method + path | Purpose |
|---|---|
| GET `/settings` | Allowed file types, size limit, states |
| GET `/options` | Buyers and recent enquiries for pick lists |
| GET `/summary` | Counts by state |
| GET `/rfqs` | List RFQs (20 per page) |
| POST `/rfqs` | Create an RFQ record, or from an existing enquiry id |
| GET `/rfqs/{rfq_id}` | Full detail with extractions, history, events, clarifications, replies |
| POST `/rfqs/{rfq_id}/upload` | Upload a file and extract a draft |
| GET `/rfqs/{rfq_id}/extractions/{extraction_id}/source` | Download the original file |
| PATCH `/rfqs/{rfq_id}/extractions/{extraction_id}` | Save a correction |
| POST `/rfqs/{rfq_id}/decision` | Approve or reject an extraction |
| POST `/rfqs/{rfq_id}/state` | Move the RFQ to another state |
| POST `/rfqs/{rfq_id}/buyer` | Link a buyer |
| POST `/rfqs/{rfq_id}/clarifications` | Draft clarification questions |
| POST `/rfqs/{rfq_id}/clarifications/{cid}/{action}` | `edit`, `approve` or `local` (write a local email file) |
| POST `/rfqs/{rfq_id}/clarifications/{cid}/reply/capture` | Record the buyer's reply |

## Background work
The upload handler parses documents in FastAPI's thread pool and returns the extraction in the same response. At startup `backend/main.py` runs `migrate_buyer_rfq(connection)` and then `recover_buyer_rfq(connection)`. Recovery moves any RFQ stuck in "Extracting" back to "Needs Review", marks its extraction as Failed, and logs an event.

## Data it owns
Defined in `schema.sql`, created by `storage.migrate()`:
`buyer_rfqs`, `buyer_rfq_events`, `buyer_rfq_extractions`, `buyer_rfq_workflow`, `buyer_rfq_revisions` (cannot be edited or deleted), `buyer_rfq_clarifications`, `buyer_rfq_replies`.
Files are saved under the data folder next to the database: `files/rfqs/<hash>.<ext>` for uploads and `outbox/buyer-rfq/<id>.eml` for local clarification emails.
It reads `enquiries`, `buyers`, `users` and `sessions`.

## Settings (env vars)
None in this module. Limits are fixed in code (10 MB file limit). The settings route says Gemini is off and email is "local export only".

## Connections
- **Uses:** `supplier_catalog_intake.parsers` (file checks and reading), `buyer_foundation.contracts` (Evidence, RFQLineItem), `supplier_discovery.storage` (database connection), `supplier_stock_monitor.mail` (`safe_header`), `operations.api` (`enforce_action`), `buyer_matching.storage` (`digest`).
- **Used by:** `buyer_matching` (reads RFQ tables and the "Ready for Matching" state), `supplier_stock_monitor/email_workspace.py` (imports `extract_and_persist` and `intake_enquiry` to create RFQs from emails), and `main.py`.

## Console UI
`frontend/components/console/RFQReviewDashboard.tsx` (review, states, clarifications).

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_buyer_rfq_extraction.py` | CSV, Excel, text and DOCX parsing, invalid files, repeat uploads |
| `backend/tests/test_buyer_rfq_intake.py` | An enquiry becomes one RFQ only once and is not changed |
| `backend/tests/test_rfq_review.py` | State flow, history, clarification and reply, permissions, restart recovery, approval checks |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_buyer_rfq_extraction.py tests/test_buyer_rfq_intake.py tests/test_rfq_review.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/intake-upload.md](context/intake-upload.md) | Creating RFQ records and uploading files |
| [context/extraction.md](context/extraction.md) | How files are read into a draft |
| [context/review-decision.md](context/review-decision.md) | Corrections, approve and reject |
| [context/state-machine.md](context/state-machine.md) | RFQ states, versions and recovery |
| [context/clarifications.md](context/clarifications.md) | Questions to the buyer and reply capture |

## Known gaps

Related open questions: OQ-002, OQ-005, OQ-017 (#4, #7), OQ-018, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The task brief said extraction uses Gemini. The code does not. Extraction is fully rule-based and the API reports `gemini_enabled: false`.
- The upload route accepts only CSV, XLSX and PDF, though the shared parser also supports DOCX and TXT. The parser tests cover DOCX and TXT, but the route blocks them.
- Scanned PDFs and OCR are not supported.
- Clarification emails are only written to a local `.eml` file. Nothing is sent from this module.
- The summary route does not report "extraction completed", but the dashboard shows a "Completed" box that reads that value. That box likely always shows 0 (unclear).
- The admin guard lets any signed-in user view RFQs (GET) while only admins can change them.
- Several states and hand-offs (what happens after "Ready for Matching") live in `buyer_matching`, not here.
- An RFQ cannot reach "Ready for Matching" without a linked buyer (422 "Link an eligible buyer before matching"). Creating an RFQ from an enquiry now also extracts the enquiry's attachments automatically. A size column in an uploaded file is read into dimensions.
- Linking a buyer to an RFQ, and moving an RFQ to "Ready for Matching", now check that buyer's country against the target market (D-008: Gulf countries, USA, EU). A country outside it, or an unknown or blank one, gives a 422 with a reason. Existing links are not changed.
- `intake_enquiry` no longer checks first and then inserts. It uses `INSERT OR IGNORE` and then reads, so two requests for the same enquiry cannot clash.
- New index: `buyer_rfqs(content_hash)`.
- The upload route reads and parses the file inside an async handler, and files are stored on local disk. See OQ-034.

## Security notes (2026-12-01)
- Console sessions are looked up through `core/auth.py` (`session_user`). The database holds sha256(cookie), so old plaintext session rows no longer match and users sign in again. The role rule of this API is unchanged.

## Update 2026-12-01
- `GET /options` now also returns each buyer's country and whether it is eligible (with the reason), so the screen can block buyers outside the target markets, unknown and demo buyers before linking.
- `GET /rfqs` items include `linked_buyer_id`.
- The RFQ screen shows a Path to matching checklist and opens a given RFQ with `?rfq=<id>`.
## Buyer account intake

The `/buyer` storefront page uses the `/api/v1/buyer-portal` routes served with `buyer_rfq` in Trade Ops. Run the standard backend migration for the account, session and request tables. Buyer credentials and sessions are separate from supplier and staff sessions. Self-registered accounts need staff validation before linking to a canonical buyer.

A signed-in buyer submits a plain request or uses the 3D box creator to enter dimensions in millimetres. Submission saves the specification with an idempotent request key and opens one RFQ in **Needs Review**. The former public catalog address redirects to the request page. Internal supplier inventory is selected by staff. Existing requests and saved rows remain in SQLite. The staff console shows the buyer's message and call or meeting preference on the RFQ. Staff still link the correct buyer, review the specification and approve the requirements before matching.

**Buyer conversations** in the console lets Super Admin assign a Sales user or Supplier Manager to a buyer RFQ. The owning buyer and permitted staff can reply on that request. Buyers propose a time and staff confirm, reschedule or cancel it. Appointment changes keep their history and use UTC.

An approved, current Export Quotations record can be explicitly published to the owning buyer by Super Admin outside the supervised pilot. The quote must bind to a shortlist originating from this RFQ. The buyer sees a safe copy of the trade terms and selling price. Acceptance checks current eligibility and is handed to staff for follow-up.

Each reviewed RFQ product line has its own current quotation and response. Publishing a revision replaces the current quotation for that line. Once the buyer accepts a line, its quotation is fixed. The thread API returns the current quotes in `quotes` and retains the newest one in `quote` for existing clients.


## Private customer access (2026-12-06)

Supplier Managers and Super Admin issue seven-day one-time access links. The invitation stores a token digest and assigns new conversations to the issuing Manager. A Manager can link an existing public packaging enquiry with the same email. The customer sets a password before accessing the request. The legacy public registration endpoint returns 410. Existing account credentials continue to work.

The customer and assigned staff can share PDF documents up to 5 MB, with up to 20 per conversation. The portal downloads files as attachments after checking ownership or staff assignment. Assigned staff post delivery status, an optional estimated date, a tracking reference and a customer-facing note. The customer sees these manual updates in the request. Staff enter carrier tracking references and delivery updates manually. Apply the additive buyer RFQ schema migration before serving the updated workspace. The local database owns these records and document bytes.
