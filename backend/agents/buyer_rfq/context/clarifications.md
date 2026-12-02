# Buyer RFQ — Clarifications

> Last verified against code: 2026-11-25

## Purpose
Ask the buyer for missing details, and record their answer. This module only prepares the question and a local email file. It does not send anything.

## How it works, step by step
1. An admin calls `POST /rfqs/{id}/clarifications`. The RFQ must be in "Needs Review", "Needs Clarification" or "Under Review".
2. Questions come from the request. If none are given, the server writes "Please confirm <field>" for every missing field in the drafts. Duplicates are removed. At least one question is needed, each under 1000 characters.
3. `enforce_action('rfq_progression', ...)` runs. A draft is saved in `buyer_rfq_clarifications` (if the same draft already exists, it is reused). The RFQ moves to "Needs Clarification".
4. The admin can `edit` the questions, `approve` the draft, or `local`. The `local` action needs an Approved draft. It writes an `.eml` file to `outbox/buyer-rfq/<id>.eml` with subject "Clarification <RFQ id>", the buyer's email as To, and `rfq@cardboardpackage.com` as From. Header values are cleaned by `safe_header`. Status becomes "Local Outbox".
5. When the buyer replies elsewhere, the admin calls `.../reply/capture` with a source id and the reply text. The clarification must be Approved or Local Outbox. A reply source id can only be used once.
6. `enforce_action` runs again. The reply is stored in `buyer_rfq_replies`, the clarification becomes "Replied", and if the RFQ was in "Needs Clarification" it moves back to "Needs Review".
7. The admin then corrects the draft by hand. The reply does not change the draft automatically.

## Key code
| Where | What |
|---|---|
| `api.py:draft_clarification` | Create a draft |
| `api.py:clarification_action` | Edit, approve, or write local file |
| `api.py:reply` | Capture a reply |
| `supplier_stock_monitor/mail.py:safe_header` | Header cleaning |

## Data it reads and writes
Writes `buyer_rfq_clarifications`, `buyer_rfq_replies`, `buyer_rfq_events`, `buyer_rfq_workflow`, and the local `.eml` file. Reads `buyer_rfqs` for the buyer email. All steps are done by an admin.

## Rules, guards and edge cases
- Email is local export only. There is no live send in this module.
- Edits and approvals only work on drafts. A version check gives 409 if the draft changed.
- A reply must be tied to an Approved or Local Outbox clarification.
- If the buyer has no email on the RFQ, the `local` action writes a file with an empty To (unclear whether this is handled).

## Tests
`test_rfq_review.py::test_clarification_reply_and_no_approval_bypass`. The local file writing has no clearly dedicated test (unclear).

## Change notes
- 2026-11-25: Initial write-up from code.
