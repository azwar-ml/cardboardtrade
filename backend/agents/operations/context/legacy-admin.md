# Operations — Legacy admin routes

> Last verified against code: 2026-11-25

## Purpose
The first version of the console (users, suppliers, buyers, pricing, freight) used to write straight to the database from Next.js. `legacy.py` moves those writes into the backend so each one runs in one safe transaction with a version check and the Operations guard.

## How it works, step by step
1. The console sends a POST to `/api/v1/operations/legacy/...`. The helper `frontend/lib/trade/legacy-actions.ts` builds the URL.
2. The `confirm_database` check runs. It needs the header `X-Expected-Trade-Database` to equal the backend's `database_fingerprint()` (a hash of the database path). A wrong value gives 409 ("Console and backend database identity differ"). A missing header gives 422. This stops the console and backend from using different database files.
3. The route starts `BEGIN IMMEDIATE`.
4. It loads the current row. If nothing would change, it returns `{"changed": false}`.
5. For updates, the sent `version` (a SHA-256 of the current values) must match the current values. Otherwise 409 "Record changed. Refresh before saving."
6. `enforce_action(...)` from `api.py` runs. A blocking policy stops the save.
7. The row is written and a line goes to `discovery_activity` (actor email, action, resource, previous and new version hashes). The route returns `{"changed": true}`.

**Routes**
| Route | What it changes | Guard operation |
|---|---|---|
| `POST /legacy/users` | New console account (scrypt password hash) | `agent_configuration` |
| `POST /legacy/users/{id}` | Role, active flag, optional new password. Deletes that user's sessions | `agent_configuration` |
| `POST /legacy/vendors` | New supplier, status `prospect` | `supplier_qualification` |
| `POST /legacy/vendors/{id}` | Supplier profile. Setting `active` needs a reviewed identity evaluation. `blocked` takes the supplier's online items offline | `supplier_qualification` |
| `POST /legacy/pricing` | The four pricing settings (`fx_pkr_per_usd`, `margin_pct`, `fob_usd_per_cbm`, `min_margin_usd_per_pc`) | `agent_configuration` |
| `POST /legacy/freight` | Freight lane rates, transit days and active flag, and origin inland rates | `agent_configuration` |
| `POST /legacy/buyers` | New buyer with a country, an optional destination port, and a first contact | `buyer_requirement_approval` |
| `POST /legacy/buyers/{id}` | Buyer profile | `buyer_requirement_approval` |
| `POST /legacy/buyers/{id}/contacts` and `/contacts/{contact_id}` | Add or update a contact | `buyer_requirement_approval` |
| `POST /legacy/buyers/{id}/activity` | Add a purchase or RFQ event; repeated `request_id` is ignored | `buyer_requirement_approval` |

## Key code
| Where | What |
|---|---|
| `legacy.py:confirm_database` | The database identity check |
| `legacy.py:version`, `check_version` | The stale-edit check |
| `legacy.py:record` | Writes the activity line |
| `legacy.py:qualified` | Checks the supplier identity evidence before activation |

## Data it reads and writes
Writes `users`, `sessions` (delete), `vendors`, `items`, `settings`, `freight_lanes`, `origins`, `buyers`, `contacts`, `buyer_events`, `discovery_activity`. Reads `qualification_jobs`, `discovery_leads`. These tables are made by the Next.js app (`frontend/lib/trade/db.ts`) and other modules. Every write comes from an admin.

## Rules, guards and edge cases
- An admin cannot remove their own admin role or deactivate themselves (409).
- Passwords are at least 8 characters.
- Activating a supplier needs: the latest verification job is Completed and Reviewed, the lead is Reviewed, the company name matches, and one finding in the `identity` category is `Supported`.
- A supplier or buyer with a blocked status cannot get new contacts or activity.
- Account managers must be active users. If selected, buyer ports must exist in `freight_lanes`.
- The Add Buyer form captures the buyer's country independently of freight. The create endpoint recognizes country names and ISO codes and saves the country name. Older callers may still supply only a valid freight lane to inherit its country. Buyer-market checks still run at RFQ and matching.
- The legacy pricing in these routes is different from the Operations pricing policy. They are separate settings.

### Route shadowing check
Both `api.py` and `legacy.py` use the prefix `/api/v1/operations`, and `api.py` is mounted first in `main.py`. The `api.py` routes begin with `/{agent}/...` (a path variable), so I checked for clashes.
- `api.py` GET routes (`/{agent}/summary`, `/history`, `/audit`) clash with nothing, because every legacy route is POST.
- `api.py` POST routes with a variable first segment: only `/{agent}/evaluations/{id}/review` (4 parts, second part fixed to `evaluations`). Legacy routes never have `evaluations` as the second part.
- The fixed `api.py` POST routes (`/pricing/policy`, `/pricing/evaluate`, `/compliance/policy`, `/compliance/scan`, `/pricing/evaluations/{id}/...`) all start with `pricing` or `compliance`. Legacy routes all start with `legacy`.
- Result: no route shadows another today. A future legacy GET such as `/legacy/summary` would be caught by `/{agent}/summary` and fail with 422, because `agent` only allows `pricing` or `compliance`.

## Tests
`test_legacy_vendor_api_cannot_bypass_policy_or_apply_stale_changes`, `test_legacy_freight_accounts_and_contacts_use_guarded_transactions`.

## Change notes
- 2026-12-04: Verified buyer creation and matching eligibility without freight lanes.
- 2026-11-25: First write-up.
