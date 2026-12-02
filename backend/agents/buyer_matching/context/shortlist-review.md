# Buyer Matching — Shortlist review

> Last verified against code: 2026-12-02

## Purpose
Let people review each candidate and turn chosen candidates into an internal sourcing proposal. An admin approves or rejects the proposal. Nothing is reserved, quoted or sent.

## How it works, step by step
1. A reviewer opens a completed, current job. `GET /jobs/{id}` returns candidates with their latest decision.
2. `POST /candidates/{id}/review` records "Reject" or "Reconfirm Stock" with a reason (at least 3 characters). Decisions are append-only. A version number guards against two people editing at once.
3. `POST /shortlists` takes a job id and candidate ids. Rejected or reconfirm-flagged candidates cannot be chosen. `engine.allocate` builds the quantity plan.
4. The plan is saved with a fingerprint, so saving the same plan twice returns the same row. Status starts as "Pending Review".
5. An admin calls `POST /shortlists/{id}/review` with Approve or Reject. To approve, an admin must first have ticked "ranking approved" in settings (`ranking_approved`). The call is checked with `enforce_action('shortlist_approval', ...)`, then status and version change.
6. Each step writes an audit entry saying `reserved: False` (and `quotation_created: False` on shortlist review).

## Key code
| Where | What |
|---|---|
| `api.py:review_candidate` | Candidate decision |
| `api.py:save_shortlist` | Build and save a proposal |
| `api.py:review_shortlist` | Admin approve or reject |
| `api.py:shortlist_data` | Adds stale flag and history |
| `engine.py:allocate` | Split rules |

## Data it reads and writes
Writes `buyer_match_decisions` and `buyer_match_shortlists`, plus `buyer_audit_log`. Reads candidates and jobs. Every write here is a human action.

## Rules, guards and edge cases
- Allocation rules: the same stock cannot be used twice in one proposal. Only compatible candidates qualify. With more than one offer, currency, price unit, grade, GSM, size and material must all be the same. Pieces and sheets are rounded down to whole units. Each supplier's MOQ is respected.
- A proposal is shown as stale if the job is stale, needs clarification, or one of its candidates was later rejected or flagged.
- Other proposals may use the same stock. Availability must be checked again before any commercial step.
- A shortlist can only be approved or rejected. The `Decision` model lists other actions, but the route refuses them.
- Settings save goes through the operations configuration check (`enforce_configuration`).

## Tests
`test_full_match_plan_review_invalidation_and_persistence` and `test_bad_inputs_and_unresolved_clarification_block_sourcing` in `test_buyer_matching.py`.

## Change notes
- 2026-11-25: Initial write-up from code.

## Update 2026-12-02: readable allocations
Shortlist responses now include `allocation_rows` (candidate id, quantity, supplier and product name). The Sourcing Shortlists tab shows them as a small table instead of raw JSON.
