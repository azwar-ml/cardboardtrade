# Operations — Compliance scan

> Last verified against code: 2026-11-25

## Purpose
The scan looks across the whole system for data that should not be trusted yet, and records what it finds so an admin can see it.

## How it works, step by step
1. An admin sends `POST /api/v1/operations/compliance/scan`. There is no body.
2. A write transaction starts and the newest compliance policy is loaded.
3. With no policy, the only finding is `POLICY_REQUIRED` (Block).
4. With a policy, the scan does two things:
   - For each catalog offer that is not verified, it adds `UNVERIFIED_CATALOG`. The outcome comes from the policy's `unverified_catalog` value. The reasons list why it is blocked or uncertain.
   - For each stock message with status `Quarantined`, it adds `INBOUND_QUARANTINE`, using the policy's `stock_quarantine` value.
5. The worst outcome becomes the decision (Allow, Warning, Needs Review, Block).
6. `persist()` saves it as a compliance evaluation with source `canonical-scan`. If nothing changed since the last scan, the same row comes back.
7. Findings that need review can be approved or rejected with `POST /compliance/evaluations/{id}/review`.

## Key code
| Where | What |
|---|---|
| `api.py:scan` | The route |
| `agents/buyer_matching/inventory.py:offers` | Supplies the catalog offers and their verified flag |
| `api.py:history` (views `communications`, `integrity`) | Filters that show the two kinds of finding |

## Data it reads and writes
Writes `ops_evaluations`, `ops_audit`. Reads catalog and inventory data and `stock_messages`. It changes no business data.

## Rules, guards and edge cases
- The scan only records findings. It does not release, delete or fix anything.
- It runs only when an admin presses the button. No schedule runs it.
- The scan returns the full evaluation, so a large catalog gives a long findings list.

## Tests
`test_policy_scan_version_and_quarantine_are_durable`.

## Change notes
- 2026-11-25: First write-up.
