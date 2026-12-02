# Operations

> The shared "guard" agents: a pricing and margin guard, a policy and data guard, the safety checks other modules call before they write, and a set of protected routes for the old console screens.
> Last verified against code: 2026-12-02

## What it does
Operations keeps two admin-set policies, one for pricing and one for compliance. It checks quotes against the pricing policy, scans stock and catalog data against the compliance policy, and records every result so an admin can review it. Other modules call its helper functions just before they save something important. If the compliance policy blocks that action, the save is stopped and the attempt is logged. A second router in the same module (`legacy.py`) handles edits to users, suppliers, buyers, pricing and freight from the older console screens, using the same guard.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | Policies, quote checks, authorization, draft binding, compliance scan, reviews, history, and the guard helpers |
| `pricing.py` | The quote maths and the check rules (no database access) |
| `legacy.py` | Protected write routes for the older console (`/legacy/...`) |
| `schema.sql` | The four `ops_*` tables |

## API routes
Prefix: `/api/v1/operations` for both routers. Guard: `admin` (from `agents/supplier_discovery/api.py`). `{agent}` is `pricing` or `compliance`.

`api.py`:
| Method + path | Purpose |
|---|---|
| `GET /{agent}/summary` | Status (Setup Required, Needs Review, Active), current policy, counts |
| `GET /{agent}/history` | Evaluations, 20 per page, with filters |
| `GET /{agent}/audit` | Audit log, 20 per page |
| `POST /pricing/policy` | Save a new pricing policy version. The minimum must be 7-12 percent (422 otherwise, D-009) |
| `POST /compliance/policy` | Save a new compliance policy version |
| `POST /pricing/evaluate` | Check one quote or a multi-line quote |
| `POST /pricing/evaluations/{id}/authorize` | Ask whether a quote may go out |
| `POST /pricing/evaluations/{id}/bind-draft` | Tie an authorized quote to an email draft |
| `POST /compliance/scan` | Scan catalog and quarantined stock messages |
| `POST /{agent}/evaluations/{id}/review` | Approve or reject an evaluation that needs review |

`legacy.py` (all POST, all need the `X-Expected-Trade-Database` header): `/legacy/users`, `/legacy/users/{id}`, `/legacy/vendors`, `/legacy/vendors/{id}`, `/legacy/pricing`, `/legacy/profit-policy` (still writes the old `profit_*` settings rows, but they are ignored since D-009, so they cannot change the fixed 7-12 band), `/legacy/freight`, `/legacy/buyers`, `/legacy/buyers/{id}`, `/legacy/buyers/{id}/contacts`, `/legacy/buyers/{id}/contacts/{contact_id}`, `/legacy/buyers/{id}/activity`.

Route clash check: both routers share the prefix, but no route in one can catch a request meant for the other today. See [context/legacy-admin.md](context/legacy-admin.md).

## Background work
None. `backend/main.py` calls `migrate()` from `api.py` at startup (last in the migration list). No worker or scheduler.

## Data it owns
Defined in `schema.sql`, created by `migrate()` in `api.py`:
- `ops_policy_versions` (each saved policy, newest wins)
- `ops_evaluations` (every check result, with a fingerprint that stops duplicates)
- `ops_decisions` (the admin's approve or reject on an evaluation)
- `ops_audit` (log of policy saves, evaluations and decisions)

It reads many tables from other modules: `users`, `buyer_match_shortlists` and candidates, catalog and inventory data (through `agents/buyer_matching/inventory.py`), `stock_messages`, `email_send_attempts`, `email_approvals`. The legacy routes write the older console tables `users`, `sessions`, `vendors`, `items`, `settings`, `freight_lanes`, `origins`, `buyers`, `contacts`, `buyer_events` and `discovery_activity`.

## Settings (env vars)
None of its own. It uses the shared database location (`TRADE_DATA_DIR`).

## Connections
- **Uses:** `agents/supplier_discovery` (admin check, connection), `agents/buyer_matching` (shortlists, inventory, quantity rules), `agents/supplier_stock_monitor/drafts.py` (for draft binding).
- **Used by:** many modules call `enforce_action` and `enforce_configuration`. See [context/enforcement-helpers.md](context/enforcement-helpers.md) for the full list. `export_quotes` also reads the policies.

## Console UI
- `frontend/components/console/OperationsDashboard.tsx` (pricing and compliance dashboards, through `/api/console/operations/...`).
- `frontend/app/console/(app)/admin/pricing/page.tsx` (the older Pricing and Freight page; it saves through `/legacy/pricing` and `/legacy/freight`, using `frontend/lib/trade/legacy-actions.ts`).
- `frontend/components/console/AgentOverview.tsx` lists the two guards.

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_operations.py` | Policy saving, quote checks, authorization and draft binding, compliance scan, legacy route guards, and worker recovery under policy changes |

To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_operations.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/pricing-policy.md](context/pricing-policy.md) | Pricing and compliance policies, and quote checks |
| [context/quote-authorization.md](context/quote-authorization.md) | Authorize a quote and bind it to a draft |
| [context/compliance-scan.md](context/compliance-scan.md) | The compliance scan |
| [context/audit-history.md](context/audit-history.md) | History, audit and review |
| [context/enforcement-helpers.md](context/enforcement-helpers.md) | `enforce_action` and `enforce_configuration` and who calls them |
| [context/legacy-admin.md](context/legacy-admin.md) | The `/legacy/...` routes |

## Known gaps

Related open questions: OQ-014, OQ-023, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The owner margin band (7-12 percent, D-009) is fixed in `core/profit_policy.py`. An Operations minimum outside it is flagged as Needs Review until an admin publishes a corrected pricing policy.
- Saving a compliance policy is not itself guarded. Only pricing policy saves go through `enforce_configuration`.
- If no compliance policy exists, or it has no rule for an action, `enforce_action` lets the action through without recording anything.
- The `ops-pricing` and `ops-compliance` entries in `backend/agents/mock_catalog.py` still hold demo numbers, but `/api/v1/agents` shows them as demo data.
- The header `X-Expected-Trade-Database` is required on legacy routes. If the console does not send it, the routes fail with 422. How the console builds it is outside this module (unclear).
