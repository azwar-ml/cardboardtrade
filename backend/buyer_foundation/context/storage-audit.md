# Buyer Foundation — Storage and audit

> Last verified against code: 2026-11-25

## Purpose
Create the shared tables that buyer agents use for events, workflow runs and the audit trail.

## How it works, step by step
1. At startup `backend/main.py` calls `storage.migrate(connection)`. It reads `schema.sql`, splits it on semicolons, and runs each statement. All use `IF NOT EXISTS`, so repeating it is safe.
2. `storage.append_event(connection_factory, event)` inserts a `BuyerWorkflowEvent` with `INSERT OR IGNORE`. It returns true if a new row was added and false if the idempotency key already existed.
3. Other modules add rows to the tables with their own SQL (for example `buyer_matching.storage.event` and `.audit`).

## Key code
| Where | What |
|---|---|
| `storage.py:migrate` | Create tables |
| `storage.py:append_event` | Idempotent event insert |
| `schema.sql` | Table definitions |

## Tables
| Table | Purpose and key columns |
|---|---|
| `buyer_workflow_events` | Event log. `event_id` (key), `event_type`, `aggregate_type`, `aggregate_id`, unique `idempotency_key`, `occurred_at`, `actor_id`, `payload`, `requires_review` (0 or 1). Indexed by aggregate |
| `buyer_workflow_runs` | Run records. `execution_id` (key), `workflow`, unique `idempotency_key`, `status`, `attempt`, `payload`, `error`, times |
| `buyer_audit_log` | Who did what. `id`, `actor_id`, `action`, `aggregate_type`, `aggregate_id`, `detail`, `created_at` |

## Data it reads and writes
It owns these three tables. Writes come from the other buyer modules. `buyer_matching` writes both events and audit rows (aggregate type `buyer_matching`). `buyer_matching` reads `buyer_audit_log` for its activity list.

## Rules, guards and edge cases
- Repeat events with the same idempotency key are silently ignored. In `buyer_matching` the key is the event kind plus the job id, so each event kind is stored once per job.
- The audit log and event tables have no triggers blocking edits or deletes (unlike matching tables). So they are not tamper-proof (unclear if intended).
- Splitting the schema on `;` would break if a statement ever contained a semicolon inside text or a trigger body. None does now.
- `buyer_workflow_runs` is created but nothing found writes to it.
- The audit log does not store reasons in a fixed form. `detail` is free JSON text chosen by each caller.

## Tests
`test_buyer_foundation.py::test_event_storage_is_idempotent_and_isolated`. The audit log is not tested here (unclear).

## Change notes
- 2026-11-25: Initial write-up from code.
