# Operations — History, audit and review

> Last verified against code: 2026-11-25

## Purpose
Every policy save, check and decision is stored and can be read back. Admins can also approve or reject a check that came out as "Needs Review".

## How it works, step by step
1. `GET /{agent}/history?page=N&outcome=...&view=...` lists evaluations, newest first, 20 per page. It returns `items` and `total`.
2. The `view` filter can be: `all`, `margin` (has a calculation), `exceptions` (has findings), `pending` (Needs Review with no decision yet, not counting quote authorizations), `communications` (has an INBOUND_QUARANTINE finding), `integrity` (has an UNVERIFIED_CATALOG finding).
3. `GET /{agent}/audit?page=N` lists the audit log, newest first, 20 per page.
4. `GET /{agent}/summary` gives the current policy, the total count, how many are pending, and the pricing inventory status.
5. `POST /{agent}/evaluations/{id}/review` takes `action` (Approve or Reject) and a `reason` (8 to 500 characters).

**What review checks**
- The evaluation must exist for that agent (404).
- It must be a "Needs Review" result (409 otherwise).
- It cannot be a quote-authorization record (409).
- The policy must not have changed since the evaluation (409, "Run a new evaluation").
- If a decision exists already, the same decision from the same admin with the same reason returns it again. Any other decision gives 409.
- For a pricing Approve, the quote is checked again. If the evidence changed, 409. Then `enforce_action(... 'pricing_exception' ...)` must pass.
- The decision is saved in `ops_decisions` and an audit line is added.

## Key code
| Where | What |
|---|---|
| `api.py:history` | Listing and filters |
| `api.py:activity` | The audit list |
| `api.py:summary` | Overview numbers |
| `api.py:review` | Decisions |
| `api.py:audit` | Adds one audit row |

## Data it reads and writes
Reads `ops_evaluations`, `ops_decisions`, `ops_audit`. Writes `ops_decisions` and `ops_audit`. A human makes every decision.

## Rules, guards and edge cases
- Nothing is deleted. The tables only grow.
- A decision cannot be changed after it is saved.
- Page numbers go up to 1,000,000. The page size is fixed at 20.
- The `legacy.py` routes write to a different log, `discovery_activity`, not `ops_audit`.

## Tests
`test_registered_admin_policy_price_persistence_and_idempotency`, `test_pricing_override_rechecks_source_before_approval`.

## Change notes
- 2026-11-25: First write-up.
