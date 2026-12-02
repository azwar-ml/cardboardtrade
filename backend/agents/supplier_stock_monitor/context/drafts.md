# Supplier Stock Monitor — Free-form email drafts

> Last verified against code: 2026-12-02

## Purpose
Lets an Admin write any email (not only stock enquiries), keep every revision, get it approved, and send it. Other parts of the system also create drafts here, for example reply drafts from the inbox, RFQ replies, and quote drafts from Operations.

## How it works, step by step
1. Create a draft with POST `/api/v1/stock/drafts` (sender, subject, text, recipients). The sender **must** equal the configured sender address (`STOCK_MAIL_FROM`). Revision 1 is saved.
2. Edit with POST `/api/v1/stock/drafts/{id}` including the current `revision`. If the revision is old, the route returns 409. A real change increases the revision, invalidates any pending approval, and saves a snapshot in `email_draft_revisions`.
3. Add attachments (POST `/{id}/attachments`), download them, or remove them. Each change is a new revision.
4. Ask for approval: POST `/{id}/approvals` with action `request`. This checks the draft is sendable and, if needed, that it is bound to a pricing evaluation. An approval row stores a hash of the whole draft.
5. A reviewer approves or rejects (a rejection needs a reason). The approval is valid only for the exact revision and hash.
6. Send: action `send` with confirmation `SEND LIVE` (see email-safety-switches.md). The submission attempt is saved first, then Resend is called once. Outcomes: "Provider Accepted", "Failed" (provider clearly refused) or "Submission Outcome Unknown" (network doubt, never auto retried).
7. `Duplicate` makes a copy with attachments. `Discard` marks the draft discarded.
8. `/outbox/list` shows approvals with delivery evidence from signed webhook events.

## Quote binding
A draft that looks commercial must be tied to a pricing evaluation before approval or sending. `requires_quote_binding` returns true when:
- the linked entity starts with something like `quote:`, `rfq:`, `offer:`, `pricing:`, or
- the subject, text or a text attachment mentions quotation, pro forma, a currency amount, "unit price", "per unit" and similar, or
- an attachment name looks commercial, or an attachment is not plain text or CSV (it cannot be read, so it is treated as commercial).
Then `operations.verify_draft_binding` must pass. `operations/api.py` calls this module's `read`, `snapshot`, `invalidate`, `require_current` and `validate_sendable` when binding a draft to a quote.
Once a draft is linked to `quote:...`, edits cannot remove that link.

## Draft attachments (`draft_files.py`)
- Allowed types: pdf, xls, xlsx, docx, txt, csv, png, jpg, jpeg. Name must be plain characters.
- Up to 10 files, 5 MiB each, 15 MiB total.
- File contents must match the extension (signature or zip structure check).
- Bytes are stored in the database (`email_draft_attachment_bytes`), with a SHA-256 hash that is re-checked before approval and send.
- There is **no** malware scan here.

## Key code
| Where | What |
|---|---|
| `drafts.py:save`, `read`, `record_revision` | Create, edit, history |
| `drafts.py:approval_action` | Request, approve, reject, send |
| `drafts.py:validate_sendable` | Final checks: sender match, at least one To address, subject, plain text only, attachments |
| `drafts.py:requires_quote_binding`, `contains_offer_price` | Commercial detection |
| `drafts.py:migrate` | Creates tables, and marks stale "Sending" attempts (older than 2 minutes) as "Submission Outcome Unknown" |
| `draft_files.py` | Attachment checks |

## Data it reads and writes
Tables: `email_drafts`, `email_draft_recipients`, `email_draft_attachments`, `email_draft_attachment_bytes`, `email_draft_revisions`, `email_approvals`, `email_send_attempts`, `email_approval_audit`. Reads `stock_delivery_events`. All writes are by an Admin.

## Rules, guards and edge cases
- Only one active approval per draft (unique index).
- HTML bodies cannot be sent: "Save a plain-text-only draft before sending".
- Max 50 recipients per draft; subject has no line breaks.
- Sends are limited to 10 per rolling 24 hours (fixed in code).
- An edit is refused while a submission attempt exists ("Review it in Outbox").
- The person who requests and the person who approves can be the same user; the code does not forbid it (unclear if intended).

## Tests
`backend/tests/test_email_drafts.py` (lifecycle), `test_resend_integration.py` (signed delivery evidence for a standalone draft), `test_email_workspace.py` (drafts created from messages and RFQs).

## Change notes
- 2026-11-25: First written from the code.

## Sending to suppressed addresses and duplicate copies (2026-11-29)
- `suppression_reason(conn, address)` in `drafts.py` returns why an address must not be emailed, or nothing. It looks at `stock_contacts.do_not_contact`, `stock_policies.opted_out` and `excluded` (through the contact's supplier), outgoing `stock_messages` with status `Bounced` or `Complained`, and `stock_delivery_events` of kind bounced, complained or suppressed.
- `validate_sendable` runs it for every recipient, so the request, approve and send steps all stop with a clear 422 message. Creating a reply draft is still allowed: the block is at send time, so an admin can still edit and remove the address.
- Duplicate: if a source attachment has no bytes row, the route raises 409 and the whole transaction rolls back.

## Outbox shows supplier access emails (2026-12-02)
- `GET /api/v1/stock/drafts/outbox/list` now also returns `supplier_access`: the latest 20 supplier invitations and password resets from `supplier_access_tokens`. Each row has type, purpose, masked recipient, supplier name, status, created and expiry time, and `provider_reference` (true or false). The token, its digest and its id are never returned. The status filter and search apply to these rows too.
- The Outbox tab in `EmailDrafts.tsx` shows them in a separate table above the draft approvals.
- Test: `backend/tests/test_supplier_structured_fields.py`. Last verified 2026-12-02.
