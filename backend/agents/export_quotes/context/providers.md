# Export Quotes — Providers

> Last verified against code: 2026-11-25

## Purpose
A provider is a freight company (forwarder or carrier) whose rates the team may use. A freight quote can only be verified if its provider is approved.

## How it works, step by step
1. An admin sends `POST /api/v1/export-quotes/providers` with the legal name, website, services, routes, evidence text and how the provider gives quotes.
2. `put()` in `api.py` turns the data into a fingerprint. If a provider with the same fingerprint already exists, no new row is made and the old one is returned.
3. A new row gets the status "Pending review" and an audit line "Created".
4. An admin calls `POST /records/provider/{id}/review` with `approve` or `reject` and a reason (1 to 1000 characters).
5. The status becomes "Approved" or "Rejected", and the audit table records who did it and why.

## Key code
| Where | What |
|---|---|
| `pricing.py:Provider` | The allowed fields. Extra fields are refused |
| `api.py:add_provider` | The route |
| `api.py:put` | Saves the record and avoids duplicates |
| `api.py:review` | Approve or reject |

## Data it reads and writes
Writes `export_records` (kind `provider`) and `export_audit`. All changes come from an admin. Nothing is automatic.

## Rules, guards and edge cases
- Services need 1 to 20 items. Routes need 1 to 50 items.
- Only `approve` and `reject` work for a provider. `verify` returns 422.
- A rejected record cannot be approved later (409). Submit a new one with better evidence.
- The website is checked only as a valid web address. The code does not visit it.
- An approved provider cannot be moved back to pending. It can only be rejected, and that is final.

## Tests
`test_freight_review_gates_and_audit` in `test_export_quotes.py` covers provider approval. Rejecting a provider that already has freight quotes is not clearly covered.

## Change notes
- 2026-11-25: First write-up.
