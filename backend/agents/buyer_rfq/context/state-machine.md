# Buyer RFQ — State machine

> Last verified against code: 2026-12-02

## Purpose
Control where an RFQ is in its life, and make sure only allowed moves happen, one person at a time.

## How it works, step by step
1. Every RFQ has a state in `buyer_rfq_workflow`. If there is no row yet, the state is "Received" with version 0.
2. `review.TRANSITIONS` lists the allowed moves:
   - Received: Extracting, Closed
   - Extracting: Needs Review
   - Needs Review: Extracting, Needs Clarification, Under Review, Closed
   - Needs Clarification: Needs Review, Closed
   - Under Review: Needs Review, Needs Clarification, Ready for Matching, Closed
   - Ready for Matching: Under Review, Closed
   - Closed: nothing
3. `POST /rfqs/{id}/state` sends the target state and the version the user saw. `review.transition` checks the version (409 if changed), checks the move is allowed (409 if not), and then updates the state and adds 1 to the version.
4. For "Ready for Matching" it also needs at least one Approved extraction, and no extraction left in "Review Required" or "Failed". A buyer must be linked, and that buyer's country must be known and in the target markets (Gulf, UK, USA or EU, D-008). With no buyer the answer is 422 "Link an eligible buyer before matching". RFQs already past this point are not changed.
5. Moves that are not "continuations" (and always moves to Under Review, Ready for Matching or Closed) call `enforce_action('rfq_progression', ...)`.
6. Every move logs an `rfq.state_changed` event with from and to.
7. "Ready for Matching" is the signal `buyer_matching` looks for. A database trigger in matching's schema also logs an event on any workflow update.

## Revisions
Corrections to a draft are separate from the RFQ state. They live in `buyer_rfq_revisions` with their own version, and cannot be changed or deleted. See the review file.

## Recovery
At startup `storage.recover` finds every RFQ stuck in "Extracting" (for example the service stopped mid-upload). It sets them to "Needs Review", adds 1 to the version, marks the RFQ extraction as Failed, and logs `rfq.extraction_interrupted` with the note that Admin retry is required.

## Migration
`storage.migrate` runs `schema.sql` statement by statement. All statements use `IF NOT EXISTS`, so it is safe to run on every start.

## Key code
| Where | What |
|---|---|
| `review.py:TRANSITIONS`, `transition`, `workflow` | State rules |
| `storage.py:migrate`, `recover` | Setup and restart recovery |
| `api.py:state_change` | State route |
| `api.py:link` | Link a buyer (also bumps the version) |

## Data it reads and writes
`buyer_rfq_workflow` (state, buyer_id, version), `buyer_rfq_events`. Moves are made by a person, except the automatic ones: Extracting at upload start, Needs Review at upload end, Needs Clarification when a clarification is drafted, Needs Review when a reply is captured, and restart recovery.

## Rules, guards and edge cases
- The `buyer_rfqs.status` column (Received, Needs Review, Approved, Rejected, Failed) is a separate old field. The routes mostly use the workflow state. The list route shows `status` and also `lifecycle` (the workflow state).
- Linking a buyer does not check the state.
- Lifecycle changes are blocked by version mismatch if two admins act together.

## Tests
`test_rfq_review.py`: `test_review_lifecycle_and_immutable_history`, `test_source_validation_and_recovery`.

## Change notes
- 2026-11-25: Initial write-up from code.
