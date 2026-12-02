# Operations — Quote authorization and draft binding

> Last verified against code: 2026-11-25

## Purpose
Before a quote goes into an email, the system checks that the quote is still safe to send. Then it ties that exact quote to that exact email draft. If the draft or the quote changes, the tie breaks.

## How it works, step by step
**Authorize (`POST /pricing/evaluations/{id}/authorize`)**
1. Load the saved pricing evaluation (404 if missing) and the current pricing and compliance policies.
2. `quote_authorization()` runs these checks in order. The first failure stops it:
   - No compliance policy value for `quote_authorization`: Block, `COMPLIANCE_POLICY_REQUIRED`.
   - Value is not Allow: Block, `QUOTE_DISABLED_BY_POLICY`.
   - Pricing policy changed since the evaluation: Block, `PRICING_POLICY_CHANGED`.
   - No approved shortlist on the quote: Block, `APPROVED_SHORTLIST_REQUIRED`.
   - Shortlist missing or out of date: Block, `SHORTLIST_UNAVAILABLE_OR_STALE`.
   - A fresh check gives a different result: Block, `PRICING_EVIDENCE_CHANGED`.
   - Fresh result is Block: `PRICING_BLOCKED`.
   - Shortlist incomplete, or a single-line quote with more than one allocation: `COMPLETE_SINGLE_ALLOCATION_REQUIRED`.
   - An admin rejected the evaluation: `PRICING_REVIEW_REJECTED`.
   - Fresh result is Needs Review and no admin review yet: Needs Review, `PRICING_REVIEW_REQUIRED`.
   - Otherwise Allow, `QUOTE_AUTHORIZED`.
3. The result is saved as a compliance evaluation with source `quote-authorization:<id>`.
4. The reply is HTTP 200 for Allow and 409 for anything else, with `evaluation_id`, `guard_evaluation_id`, `correlation_id`, `decision` and `codes`.

**Bind to a draft (`POST /pricing/evaluations/{id}/bind-draft`)**
1. The body has `draft_id` and `revision`. The draft is read through `agents/supplier_stock_monitor/drafts.py` (`read`, `require_current`, `validate_sendable`).
2. If the draft already names a different quote (`related_business_entity` starting with `quote:`), return 409.
3. A different quote cannot be bound to the same revision. Create a new revision first.
4. If a send attempt already exists for the draft, return 409.
5. Authorization is run again. Anything other than Allow gives 409 with the code.
6. A compliance evaluation with source `quote-draft:<draft id>` is saved. It holds the revision and a hash of the draft content.
7. If the binding is new, the draft's earlier approval is invalidated.

**Check at send time (`verify_draft_binding`)**
`drafts.py` calls this when it prepares to send. It fails with 409 unless the revision, the content hash and the compliance policy version still match, the pricing evidence is still there, and authorization is still Allow. A draft that declares a `quote:` entity must have a binding. Older drafts with no quote are let through. If the `ops_evaluations` table does not exist, the check is skipped unless the draft needs it.

## Key code
| Where | What |
|---|---|
| `api.py:quote_authorization` | The list of checks |
| `api.py:authorize_quote` | The authorize route |
| `api.py:bind_draft` | The binding route |
| `api.py:verify_draft_binding` | Re-check before sending |

## Data it reads and writes
Writes `ops_evaluations` (compliance rows) and `ops_audit`. Reads `ops_evaluations` (pricing rows), `ops_decisions`, `ops_policy_versions`, `buyer_match_shortlists`, `email_send_attempts`, `email_approvals` and the draft tables. It can also invalidate a draft approval. All of this runs on an admin request or on a send attempt.

## Rules, guards and edge cases
- Authorization only works for quotes that are tied to an approved shortlist.
- Evaluations with the source `quote-authorization:` cannot be reviewed directly (409). Review the pricing evaluation instead.
- Authorize, bind and verify all run again against current data, so old results do not count.
- Binding does not send anything. Sending is in the stock monitor module and stays behind its own switches.

## Tests
`test_multi_allocation_quote_and_exact_email_binding`, `test_generic_commercial_drafts_cannot_enter_approval`, `test_pricing_override_rechecks_source_before_approval`.

## Change notes
- 2026-11-25: First write-up.
