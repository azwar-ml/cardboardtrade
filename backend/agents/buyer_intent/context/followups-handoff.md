# Buyer Intent — Follow-ups and hand-off

> Last verified against code: 2026-11-25

## Purpose
Shows what staff should do next for each assessment, and passes approved, complete requirements on to RFQ triage and buyer matching.

## How it works, step by step
1. When an assessment is saved, each recommended action becomes a row in `buyer_intent_followups` with status Pending.
2. Staff open `GET /followups`. Rejected assessments are left out. Each row shows the buyer, the source and the recommendation.
3. A reviewer calls `POST /followups/{id}` with status Reviewed, Dismissed or Deferred, a reason, and the row `version`. Deferring needs a future date with a time zone. Assigning to another user is allowed only for admins, and the user must be active.
4. Clarification: for an approved, current RFQ assessment with missing fields, an admin calls `POST /signals/{id}/clarification`. It creates a draft in RFQ Triage (`agents/buyer_rfq/api.py:draft_clarification`) with one "Please confirm ..." question per missing field. Nothing is sent to the buyer.
5. Hand-off: `GET /signals/{id}/handoff` returns the approved requirements (shape `Handoff`) only if the assessment is Approved, current, has no missing fields, and has no ambiguities. For an RFQ, RFQ Triage must also have approved the source requirements.
6. The hand-off route only returns data. It says `matching_executed: false`. Buyer matching reads it itself: `agents/buyer_matching/requirements.py` imports `handoff` and also lists approved intent assessments as inputs.

## Key code
| Where | What |
|---|---|
| `service.py:run` | Creates follow-up rows |
| `api.py:followups`, `api.py:followup` | List and update |
| `api.py:clarification` | Draft through RFQ Triage |
| `api.py:handoff` | Gate and return requirements |
| `models.py:Handoff` | Hand-off shape |
| `buyer_matching/requirements.py` | The consumer |

## Data it reads and writes
- Writes `buyer_intent_followups` (status, assignee, due date, reason, version) and the audit log.
- Creates a clarification draft in the RFQ module.
- Follow-up changes are human. Creating the rows is automatic.

## Rules, guards and edge cases
- Follow-ups do not create real tasks. The settings route says `internal_tasks_supported` is false.
- A follow-up update fails with 409 if the row version is old, the assessment is stale or replaced by a newer one, or it was rejected.
- Ageing sources get an "Review ageing source" action after `followup_after_days` (default 3). It does not assume the buyer ignored anything.
- No email or message is sent by this module. Sending an RFQ clarification is a separate step in RFQ Triage.
- Hand-off needs only a signed-in user, not an admin.

## Tests
`test_buyer_intent.py` for this module. The matching side is in `test_buyer_matching.py`.

## Change notes
- 2026-11-25: First written from the current code.
