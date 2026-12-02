# Operations — Enforcement helpers

> Last verified against code: 2026-11-25

## Purpose
`enforce_action` and `enforce_configuration` are the safety gates. Other modules call them just before they save something important. If the admin-set compliance policy says "Block" or "Needs Review" for that kind of action, the save is stopped.

## How it works, step by step
**`enforce_action(conn, operation, resource, actor, version)`**
1. If the `ops_policy_versions` table does not exist yet, return (old databases are not blocked).
2. Check the actor is an active user. The role must be `admin`. For the `buyer_matching` operation, `sales` is also allowed. Otherwise raise 403.
3. Load the newest compliance policy and look up `protected_actions[operation]`. If there is no policy or no rule for this operation, return and record nothing.
4. Save an evaluation with source `action:<operation>:<resource>`. The `version` argument is part of its fingerprint, so a changed request is a new evaluation.
5. If the rule is `Allow`, return.
6. If the rule is `Needs Review` and an admin has already approved this evaluation, return.
7. Otherwise roll back the caller's whole transaction, save the denial, commit it, and raise HTTP 409. The error holds `evaluation_id` and `correlation_id`. For `Needs Review`, the admin can approve the evaluation in the Operations screen and the caller can try again.

**`enforce_configuration(conn, resource, actor, current, proposed)`**
A shortcut that calls `enforce_action` with the operation `agent_configuration`. The version is a digest of the current and proposed settings.

The caller must hold an immediate write transaction. Step 7 rolls it back.

## Key code
| Where | What |
|---|---|
| `api.py:enforce_action` | The gate |
| `api.py:enforce_configuration` | Settings-change shortcut |
| `api.py:verify_draft_binding` | Related check used by email sending |

## Data it reads and writes
Reads `users`, `ops_policy_versions`, `ops_decisions`. Writes `ops_evaluations` and `ops_audit` (through `persist`).

## Rules, guards and edge cases
- Every caller imports the helper inside the function, not at the top of the file. This avoids a circular import.
- A blocked action returns 409, not 403. A wrong role returns 403.

### Every caller
| Module and file | Helper and operation or resource |
|---|---|
| `operations/api.py` | `enforce_configuration` for `pricing` policy saves; `enforce_action` `pricing_exception` on pricing review approve |
| `operations/legacy.py` | `agent_configuration` (create user, update user, legacy pricing, legacy freight); `supplier_qualification` (update vendor, new vendor); `buyer_requirement_approval` (update buyer, add or update contact, new buyer, buyer activity) |
| `export_quotes/api.py` | `commercial_outbound` when approving a sales quote |
| `buyer_discovery/management.py` | `enforce_configuration` for `buyer-discovery` (settings and an action) |
| `buyer_intent/api.py` | `enforce_configuration` for `buyer-intent` |
| `buyer_matching/api.py` | `buyer_requirement_approval`, `buyer_matching` (retry), `shortlist_approval`; `enforce_configuration` for `buyer-matching` |
| `buyer_matching/service.py` | `buyer_matching` (several places, including the worker) |
| `buyer_rfq/api.py` | `rfq_progression` (three places) |
| `buyer_rfq/review.py` | `rfq_progression` |
| `supplier_catalog_intake/api.py` | `enforce_configuration` for `catalog` |
| `supplier_catalog_intake/workflow.py` | `catalog_publication` |
| `supplier_discovery/scheduling.py` | `enforce_configuration` for `supplier-discovery` |
| `supplier_qualification/api.py` | `supplier_qualification`; `enforce_configuration` for `qualification` |
| `supplier_stock_monitor/api.py` | `enforce_configuration` for `stock-supplier:<id>` and `stock` |
| `supplier_stock_monitor/communications.py` | `commercial_outbound` for stock messages |
| `supplier_stock_monitor/drafts.py` | `commercial_outbound` (approving a draft); also `verify_draft_binding` before sending |
| `supplier_stock_monitor/workflow.py` | `inventory_approval` |

Not covered: `supplier_stock_monitor/email_workspace.py` and `workflow_console.py` do not call these helpers. Whether that is on purpose is unclear.

## Tests
`test_operations.py` (for example `test_legacy_vendor_api_cannot_bypass_policy_or_apply_stale_changes`, `test_queued_worker_rechecks_changed_policy_and_role`, `test_inventory_publication_process_recovery`).

## Change notes
- 2026-11-25: First write-up.
