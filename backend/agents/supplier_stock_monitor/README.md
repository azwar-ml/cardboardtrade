# Supplier Stock Monitor (Agent #4)

> Asks suppliers by email whether their stock is still real, reads their replies, and lets an Admin approve any change to inventory.
> Last verified against code: 2026-12-02

## What it does
An Admin picks an approved supplier and some of its products. The module writes a polite enquiry email as a **draft**. The Admin reviews and approves it. Nothing is sent until the Admin approves it and the email safety switches allow it. When the supplier replies, the module reads the email and any CSV, XLSX or PDF attachment, and proposes changes to quantity, price, lead time and so on. The Admin approves each change field by field before inventory is updated.

The module also holds a general email workspace. This includes free-form drafts with approval, an inbox view, and a way to turn an inbound email into a buyer RFQ for review.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | Main HTTP routes (`/api/v1/stock`), the Resend webhook route (`/api/v1/stock-hooks`), and a request-size limit (`StockBodyLimit`) |
| `domain.py` | Rules: is a supplier allowed to be contacted, which products are watched (`sync_watch`), how fresh is stock, the `stock_inventory_freshness` view |
| `communications.py` | Builds enquiry drafts, dispatches an approved enquiry, ingests incoming replies, creates follow-up drafts |
| `mail.py` | Email settings (`config()`), mock and Resend senders, webhook signature check, inbound fetch from Resend |
| `attachments.py` | Checks and stores reply attachments, runs the malware scan if one is installed |
| `extraction.py` | Reads supplier text with fixed rules (no AI) and checks extracted values |
| `ai.py` | Optional Gemini helper, used only when the fixed rules find nothing |
| `workflow.py` | Background worker, the LangGraph reply-processing steps, `approve_proposal`, restart recovery |
| `drafts.py` | Free-form email drafts, revisions, approval, and live send (`/api/v1/stock/drafts`) |
| `draft_files.py` | Rules for files attached to free-form drafts |
| `email_workspace.py` | Inbox, read/unread, simple classification, reply drafts, RFQ hand-off |
| `workflow_console.py` | Hand-off of reviewed RFQs to the Buyer Intent agent (despite the folder name, this is not about stock) |
| `models.py` | Data shapes and the settings model |
| `storage.py` | Database helpers, `migrate()`, audit log, file folders |
| `schema.sql` | Table definitions for the stock tables |

## API routes
All routes need an **admin** login, except the webhook, which is protected by a signature.

Prefix `/api/v1/stock` (admin):
| Method + path | Purpose |
|---|---|
| GET `/options`, `/summary`, `/email-overview` | Dropdown data, dashboard numbers and status, email totals |
| GET `/suppliers`; POST `/suppliers/{id}/policy`, `/suppliers/{id}/contacts` | List suppliers, set monitoring policy, record contacts |
| GET `/inventory`; POST `/inventory/{watch_id}/policy` | Watched products and their freshness; per-product freshness days |
| GET/POST `/requests`; POST `/requests/{id}/action` | Stock requests; close, cancel or schedule a follow-up |
| POST `/messages/{id}/review` | Edit, approve, reject, cancel or dispatch an enquiry |
| GET `/messages`, `/messages/{id}`, `/messages/{id}/outbox` | Message list, detail, download of the local test `.eml` file |
| POST `/inbound/simulate` | Fake a supplier reply (mock mode only) |
| POST `/messages/{id}/release` | Manually link a quarantined reply to a request |
| POST `/messages/{id}/attachments`, `/messages/{id}/attachments/retrieve`; GET `/attachments/{id}` | Upload, fetch from Resend, download attachments |
| POST `/messages/{id}/process` | Queue a reply for reading |
| GET `/proposals`; POST `/proposals/{id}/review` | Proposed changes; approve, reject, correct, ask a question, or match to a product |
| GET `/followups`, `/activity` | Follow-up list, job and audit history |
| POST `/tick`, `/settings`, `/retention` | Run one cycle now, change settings, delete old attachments |

Other prefixes:
| Prefix | Purpose |
|---|---|
| `/api/v1/stock/drafts` (admin) | Free-form drafts, attachments, revisions, approvals, outbox (the list also returns `supplier_access` rows, see `context/drafts.md`) |
| `/api/v1/stock/email-workspace` (admin) | Inbox, classify, reply drafts, RFQ extraction |
| `/api/v1/stock/workflow-console` (admin) | List reviewed RFQs and start a Buyer Intent job |
| `/api/v1/stock-hooks/resend` (signature only) | Resend webhook for delivery events and inbound mail |

## Background work
`backend/main.py` starts it in the app start-up code. It runs `migrate_stock()`, `migrate_drafts()` and `migrate_email_workspace()`, then `recover_stock()`, then starts `stock_worker()` as a background task (`app.state.stock_task`). The worker:
- runs a monitoring cycle every `monitor_interval_seconds` (default 60). A cycle creates follow-up drafts and, if `automatic_drafts` is on, new enquiry drafts for stale products. **It never sends email.**
- picks up queued reply jobs one at a time.

On restart, `recover()` re-queues jobs that were mid-processing and marks any message stuck in "Dispatching" as "Dispatch Uncertain" so it is never resent by accident.

## Data it owns
Stock tables, defined in `schema.sql` (run by `storage.migrate()`): `stock_settings`, `stock_policies`, `stock_contacts`, `stock_watch`, `stock_requests`, `stock_messages`, `stock_attachments`, `stock_jobs`, `stock_proposals`, `stock_audit` (cannot be edited or deleted), `stock_delivery_events`, `stock_events`, `stock_ai_usage`, `stock_ai_cache`. It also creates the view `stock_inventory_freshness`.

Draft tables, created by an inline `migrate()` in `drafts.py`: `email_drafts`, `email_draft_recipients`, `email_draft_attachments`, `email_draft_attachment_bytes`, `email_draft_revisions`, `email_approvals`, `email_send_attempts`, `email_approval_audit`.

Workspace tables, created by an inline `migrate()` in `email_workspace.py`: `email_message_state`, `email_rfq_processing`.

Files on disk (next to the database): `outbox/stock-monitor/` (test emails) and `stock-attachments/`.

Reads from other modules: `vendors`, `users`, `items`, `catalog_products`, `buyers`, `contacts`, `qualification_jobs`, `discovery_leads`, `settings`, the `buyer_rfq*` tables, the `buyer_intent_*` tables, and `ops_*` tables through `agents.operations`. It **writes** to `items` and `catalog_products` (on approved inventory changes) and to `buyer_rfqs`, `buyer_rfq_extractions`, `buyer_rfq_events`, `buyer_rfq_workflow` (RFQ hand-off).

## Settings (env vars)
Values are never shown here. See `context/email-safety-switches.md` for how they combine.
| Name | What it controls |
|---|---|
| `STOCK_EMAIL_MODE` | `mock` (default, writes local files) or `resend` (real provider) |
| `STOCK_ENVIRONMENT` | Must be `production` for live sending |
| `STOCK_RESEND_DOMAIN_VERIFIED` | Must be `true` for live sending |
| `STOCK_LIVE_SEND_AUTHORIZATION` | Must be `authorized` for live sending |
| `RESEND_API_KEY` | Resend login; needed for live sending and inbound fetch |
| `STOCK_INBOUND_AUTHORIZED` | `true` allows real inbound email |
| `STOCK_WEBHOOK_SECRET` | Signing secret for webhook checks |
| `STOCK_MAIL_FROM`, `STOCK_REPLY_TO` | Sender and reply-to addresses |
| `STOCK_TRUSTED_AUTHSERV_ID` | Server name trusted to vouch for a sender's identity |
| `STOCK_REQUIRE_MALWARE_SCAN` | `true` rejects attachments if no scanner is installed |
| `STOCK_GEMINI_KEY_NAME`, `STOCK_GEMINI_FREE_TIER_CONFIRMED` | Optional AI help (also needs `ai_enabled` in settings) |

Operator settings (stored in `stock_settings`, edited on the Settings tab) include freshness days, follow-up timing, `daily_limit`, `automatic_drafts`, `ai_enabled`, `attachment_mb` and `retention_days`.

## Connections
- **Uses:** `supplier_discovery` (admin check, database connection), `supplier_qualification` (Gemini helper, and a supplier's identity review), `supplier_catalog_intake` (file parsers, product normalization), `operations` (approval and policy checks), `buyer_rfq` (RFQ hand-off), `buyer_intent` (hand-off), Resend (email), Gemini (optional).
- **Used by:** `buyer_matching/inventory.py` (calls `domain.eligibility`, `inventory`, `freshness` to decide which stock is trustworthy), `buyer_rfq/api.py` (`mail.safe_header`), `operations/api.py` (draft functions for quote binding), `main.py`, `backend/stock_qa.py`.

## Console UI
- `frontend/components/console/SupplierStockMonitor.tsx` — the Supplier Stock Monitor page (`/console/admin/agents/supplier-stock`).
- `frontend/components/console/EmailDrafts.tsx` — compose, drafts, outbox.
- `frontend/components/console/EmailOperationsDashboard.tsx` — "Email & RFQ Operations" page (`/console/admin/email-operations`).

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_stock_monitor.py` | Supplier rules, requests, mock send, replies, extraction, proposals, malware scan, settings |
| `backend/tests/test_email_drafts.py` | Draft lifecycle |
| `backend/tests/test_email_workspace.py` | Inbox, classification, reply drafts, RFQ hand-off, reconcile |
| `backend/tests/test_resend_integration.py` | Resend signatures, delivery events, inbound mail, attachments, idempotency |

Manual QA helpers: `backend/stock_qa.py` (builds a throwaway database), `backend/tests/serve_resend_qa.py`, `serve_supplier_final_qa.py`, `serve_supplier_walkthrough_qa.py`.

To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_stock_monitor.py tests/test_email_drafts.py tests/test_email_workspace.py tests/test_resend_integration.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/stock-requests-policies.md](context/stock-requests-policies.md) | Who may be contacted, requests, freshness, `sync_watch` |
| [context/resend-mail-webhooks.md](context/resend-mail-webhooks.md) | Sending, receiving, webhook signature check |
| [context/email-safety-switches.md](context/email-safety-switches.md) | Exactly what must be true before real email goes out |
| [context/attachments.md](context/attachments.md) | Reply attachments and the malware scan |
| [context/ai-extraction-proposals.md](context/ai-extraction-proposals.md) | Reading replies, proposals, approval |
| [context/drafts.md](context/drafts.md) | Free-form drafts, approval and send |
| [context/email-workspace.md](context/email-workspace.md) | Inbox and RFQ hand-off |

## Known gaps

Related open questions: OQ-005, OQ-012, OQ-013, OQ-017 (#1, #9), OQ-020, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- There are two separate ways to send email: stock enquiries (`stock_messages`) and free-form drafts (`email_drafts`). They have different daily limits (a setting, default 10, versus a fixed 10 per 24 hours) and different rules in mock mode.
- `workflow_console.py` is about buyer RFQs and Buyer Intent, not stock. Its folder is probably wrong.
- The inbox can create buyer RFQs on its own with a simple text matcher, which overlaps with the Buyer RFQ module.
- The `buyer_linked` count on the stock summary is always 0.
- Outbound draft attachments are not malware scanned. Inbound reply attachments are scanned only if `clamscan` is installed, unless `STOCK_REQUIRE_MALWARE_SCAN=true`.
- How environment variables get loaded from `.env` is not visible in this module (unclear).

## Hardening notes (2026-11-29)
- Admin email drafts can no longer be sent to a suppressed address. `drafts.validate_sendable` checks every To, Cc and Bcc address: contact marked do not contact, supplier opted out or excluded, or an earlier message to that address bounced or got a complaint. The error says which address and why (HTTP 422). This covers request, approve and send.
- A supplier reply is no longer auto-declined. See `context/ai-extraction-proposals.md`.
- **Portal stock (2026-12-02, OQ-053):** `domain.eligibility(..., portal_stock=True)` lets stock that arrived through the supplier portal count without a linked Agent #2 qualification run and without an enabled monitoring policy, but only when the portal account is not suspended, the email is verified, both the company and document reviews are approved, and the facility is in Pakistan. Monitored (email) stock keeps the old rules. `buyer_matching/inventory.offers()` passes the flag per lot.
- Eligibility now accepts Pakistan evidence from the lead, the approved supplier-portal facility address, or a `vendors.country` column if one exists. Any evidenced non-Pakistan country still blocks. A blank country is not evidence either way.
- Duplicating a draft whose attachment bytes are missing now returns 409 and leaves nothing behind.
- The next follow-up date is counted from the real send time.
- New indexes: `stock_jobs(status)`, `stock_requests(status,next_followup_at)`, `stock_messages(vendor_id,direction,sent_at)`, `stock_audit(action,id)`.
- Tests: `tests/test_hardening_batch.py`.

## Security notes (2026-12-01)
- `drafts.suppression_reason` now also finds bounces, complaints and suppressions for admin draft sends. Those record their provider id in `email_send_attempts`, so the check joins `stock_delivery_events` to `email_send_attempts`, the approval and the draft recipients. Test: `backend/tests/test_security_hardening.py`.
