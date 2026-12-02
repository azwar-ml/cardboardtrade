# Supplier Stock Monitor — Email workspace and RFQ hand-off

> Last verified against code: 2026-11-29

## Purpose
A mailbox-style view for Admins ("Email & RFQ Operations"). It shows all stored messages, lets the Admin mark read, classify, draft replies, and turn an inbound email into a buyer RFQ that a human then reviews.

## How it works, step by step
1. GET `/api/v1/stock/email-workspace/overview` returns counts and a health panel (key configured, domain verified, webhook secret, inbound enabled, live send enabled, last events). It never shows secret values.
2. GET `/messages` lists messages from `stock_messages` with filters (search, direction, status, classification, unread, dates, sort, paging). GET `/messages/{id}` shows one message with its attachments, audit trail and conversation.
3. POST `/messages/{id}/read` toggles read or unread. POST `/messages/{id}/classify` applies simple keyword rules (`email-rules-v1`) and saves one label such as Buyer RFQ, Supplier quotation, Stock availability update, Product catalog, Order inquiry, or "Requires human review". No AI is used.
4. POST `/messages/{id}/draft` creates a reply, reply-all or forward draft through `drafts.save` (see drafts.md), linked as `email:{id}`.
5. POST `/messages/reconcile` fetches one email from Resend by its id if the webhook missed it, ingests it, then retrieves attachments. Needs inbound enabled.
6. POST `/messages/{id}/rfq` hands an inbound email to RFQ review (below).
7. GET `/rfqs` lists buyer RFQs. POST `/rfqs/{rfq_id}/reply-draft` creates a reply draft from an **approved** RFQ extraction.

## RFQ hand-off and overlap with Buyer RFQ
`extract_rfq` does this:
- Refuses outbound and quarantined messages.
- Calls `buyer_rfq.storage.intake_enquiry` to create a row in `buyer_rfqs` (source id `stock-message:{id}`).
- Builds its own simple draft (`_body_draft`) with patterns for quantity plus unit and for words like corrugated, cardboard, carton. Parser name `deterministic-email-v1`. Review is always required.
- Inserts that draft into `buyer_rfq_extractions`, sets the RFQ to "Needs Review" and inserts a `buyer_rfq_workflow` row.
- For each stored CSV, XLSX or PDF attachment it calls `buyer_rfq.storage.extract_and_persist`, which is the normal Buyer RFQ extractor. Failures are listed but do not stop the hand-off.
- Saves the link in `email_rfq_processing`.
So this module **writes directly into Buyer RFQ tables**, and the email-body parser is a second, simpler parser that lives outside `backend/agents/buyer_rfq`. Approval and later steps use the Buyer RFQ screens.

## `workflow_console.py`
Despite the name, this file is not part of the stock reply flow. It has two routes under `/api/v1/stock/workflow-console`: GET lists buyer RFQs that are approved and linked to a buyer, plus recent Buyer Intent jobs for RFQs. POST (status 202) starts a Buyer Intent job for a reviewed RFQ using `agents.buyer_intent.service`. It belongs conceptually to Buyer RFQ or Buyer Intent.

## Key code
| Where | What |
|---|---|
| `email_workspace.py:overview`, `messages`, `message_detail` | Mailbox views |
| `email_workspace.py:_classification` | Keyword rules |
| `email_workspace.py:create_message_draft` | Reply and forward drafts |
| `email_workspace.py:reconcile_inbound` | Fetch a missed email |
| `email_workspace.py:extract_rfq`, `_body_draft`, `reply_draft` | RFQ hand-off |
| `workflow_console.py` | Buyer Intent hand-off |

## Data it reads and writes
Creates `email_message_state` (read flag and classification) and `email_rfq_processing` (message to RFQ link) via an inline `migrate()` called from `main.py`. Reads `stock_messages`, `stock_attachments`, `stock_audit`, `email_approvals`, `email_send_attempts`, `stock_delivery_events`, `buyer_rfqs`, `buyer_rfq_workflow`, `buyer_rfq_extractions`. Writes to `buyer_rfqs`, `buyer_rfq_extractions`, `buyer_rfq_events`, `buyer_rfq_workflow` and audit rows. Every write comes from an Admin click.

## Rules, guards and edge cases
- Only inbound, non-quarantined messages can enter RFQ processing.
- Reply drafts for RFQs require an approved extraction, and contain a reminder that price and delivery are "subject to separate verification and approval".
- The extraction status line in `extract_rfq` has the same value on both sides of an if/else (`"Needs Review"` either way), so failures do not change the status; they are listed in the `error` field.
- `overview` counts "outgoing" by adding stock messages and provider-accepted drafts together.

## Tests
`backend/tests/test_email_workspace.py`: auth and health, inbox search/read/classify/draft/RFQ hand-off, quarantine blocking, filters, reconcile.

## Change notes
- 2026-11-25: First written from the code.
