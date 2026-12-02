# Buyer Intent — Review priority

> Last verified against code: 2026-11-25

## Purpose
Gives staff a number from 0 to 100 that says which assessment to look at first. It is about work order, not about how likely the buyer is to buy. The code and the settings screen both say this.

## How it works, step by step
1. `rules.py:analyze` adds up points from settings:
   - Formal RFQ: `formal_rfq_weight` (default 25)
   - Explicit quantity: `quantity_weight` (15)
   - A calendar date for a deadline: `deadline_weight` (15)
   - Core specs complete (product, material, gsm, dimensions, quantity all present): `complete_specs_weight` (15)
   - Linked to an existing buyer: `buyer_relationship_weight` (10)
   - Minus `missing_penalty` (5) for each missing field.
2. The total is cut to the range 0 to 100. The list of reasons and points is saved as `priority_rationale`.
3. Completeness is a separate number: share of 7 key fields present.
4. An "opportunity" flag is true if the categories include formal RFQ, pricing, sample, stock availability or purchase readiness, and the RFQ is not closed.
5. "High priority" means the effective priority is at least `high_priority_threshold` (default 60) and the review is still pending.
6. A reviewer can approve, reject or reopen an assessment, or override the priority (`POST /signals/{id}/priority`). The override is saved as a new review row. The effective priority is the latest override, or else the computed one.

## Key code
| Where | What |
|---|---|
| `rules.py:analyze` | Priority, rationale, completeness, opportunity |
| `models.py:Settings` | Weights and threshold |
| `api.py:review`, `api.py:priority` | Human decisions |
| `service.py:reviewed`, `service.py:describe` | Current review status and effective priority |

## Data it reads and writes
- Writes `buyer_intent_assessments` (priority, rationale, completeness, opportunity) and `buyer_intent_reviews` (every human action).
- Reviews are human. Priority numbers are automatic.

## Rules, guards and edge cases
- A review or override needs a reason of at least 3 characters.
- A `review_version` must match the latest review id. If not, 409 "Review changed; refresh". This stops two people overwriting each other.
- Reviews are blocked (409) if the source or settings changed since the assessment ("stale") or a newer assessment exists.
- Assessments and reviews cannot be changed or deleted in the database. Corrections are new rows.
- Rejected assessments drop out of opportunities and counts.
- No money value or purchase probability is calculated.

## Tests
`test_buyer_intent.py`. The exact weights tested: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
