# Buyer RFQ — Review and decision

> Last verified against code: 2026-11-25

## Purpose
Let an admin correct a draft and then approve or reject it. Corrections never overwrite the original. Each one is a new version.

## How it works, step by step
1. The admin opens `GET /rfqs/{id}`. For each extraction the server shows the "effective" draft: the newest correction if one exists, otherwise the original, plus its version number and rejected item numbers.
2. To correct, the admin calls `PATCH /rfqs/{id}/extractions/{eid}` with the new draft, rejected item indexes, the version they saw, and a note (3 to 2000 characters). The RFQ must be in "Needs Review", "Needs Clarification" or "Under Review". The version must match, or the call fails with 409.
3. A new row goes into `buyer_rfq_revisions` with version + 1. The extraction goes back to "Review Required". An event is logged.
4. To decide, the admin calls `POST /rfqs/{id}/decision` with `approve` or `reject`. The RFQ must be in "Needs Review" or "Under Review".
5. For approve, `review.validate_approval` runs. Then `enforce_action('rfq_progression', ...)` runs. Then the extraction status is set to Approved or Rejected and an event is logged.
6. Repeating the same decision returns the current detail without change.

## Key code
| Where | What |
|---|---|
| `review.py:effective` | Newest version of a draft |
| `review.py:validate_approval` | Approval checks |
| `api.py:correct` | Save a correction |
| `api.py:decide` | Approve or reject |

## Data it reads and writes
Writes `buyer_rfq_revisions` (append only; database triggers block updates and deletes), `buyer_rfq_extractions.status`, and `buyer_rfq_events`. Every write is a human action.

## Rules, guards and edge cases
- Approval fails (422) if any missing fields remain or no valid item is left.
- Each kept item must have a product name, a material, a positive quantity, and a unit from: pcs, pieces, sheets, kg, ton, tons, tonnes, boxes. Numbers must be finite.
- Rejected item indexes must be inside the item list.
- A stale version gives 409 "Extraction changed; refresh".
- A rejected item is ignored when matching reads the RFQ later.
- Approving an extraction does not move the RFQ state. A separate state call is needed.

## Tests
`test_rfq_review.py`: `test_review_lifecycle_and_immutable_history`, `test_invalid_numeric_and_unit_approval`, `test_rejected_items_and_cross_rfq_ownership`.

## Change notes
- 2026-11-25: Initial write-up from code.
