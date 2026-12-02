# Buyer Matching — Invalidation and clarification

> Last verified against code: 2026-12-01

## Purpose
Stop people from acting on old results, and record when a match cannot move forward until the buyer or source is clarified.

## How it works, step by step
**Stale detection**
1. Database triggers (in `schema.sql`) add a row to `buyer_match_events` when any of these change: catalog products, stock watch, stock proposals, stock policies, vendors, qualification jobs, RFQ workflow, RFQ corrections or review, enquiries, intent reviews or assessments.
2. The worker (`service.worker`) sees unprocessed events and runs `service.synchronize`.
3. `synchronize` checks each completed job that has no invalidation row. If it is stale it inserts a `buyer_match_invalidations` row, writes an audit entry, and adds a `match.invalidated` event to the shared event table. Then events are marked processed.
4. A job is stale when the requirement changed or is no longer Approved, the inventory fingerprint changed, the policy (settings) changed, an invalidation row exists, or the requirement review version moved on.
5. Invalidation never starts a new match. A person must run matching again.

**Clarification**
1. `POST /jobs/{id}/clarification` adds a "Needs Clarification" decision with a reason. No message is sent.
2. While that decision exists, the job's `needs_clarification` is true. Candidate review, shortlist save and shortlist approval are blocked (HTTP 409).
3. The message tells the user to fix the source in RFQ Triage, then prepare and match its new version.

## Key code
| Where | What |
|---|---|
| `service.py:get_job` | Works out `stale` and `needs_clarification` |
| `service.py:synchronize` | Writes invalidations |
| `service.py:recover` | Restart recovery |
| `api.py:clarify`, `api.py:current` | Clarification and the "current job" guard |

## Data it reads and writes
Writes `buyer_match_invalidations`, `buyer_match_events` (processed flag), `buyer_match_decisions`, `buyer_audit_log`, `buyer_workflow_events`.

## Rules, guards and edge cases
- Failed job retry: only if the attempt count is under 2 and the job is not stale. It turns AI off and calls `enforce_action('buyer_matching', ...)`.
- Job queue: at most 10 jobs Queued or Running, else HTTP 429.
- The same inputs (requirement, version, review, inventory, policy) give the same job fingerprint, so a repeat request returns the existing job.
- A running job is checked again before saving. If anything changed it fails with a clear message.
- No API route removes a "Needs Clarification" decision. The block ends only when a new requirement version and a new job are made. Whether this is intended is unclear.
- `synchronize` checks staleness using a made-up admin identity tied to the job's original user id.

## Tests
`test_rfq_import_corrections_and_lifecycle_invalidation`, `test_restart_retries_and_ai_gate`, `test_bad_inputs_and_unresolved_clarification_block_sourcing` in `test_buyer_matching.py`.

## Change notes
- 2026-12-01: `service.get_job(c,id,u,state)` takes an optional shared `state` dict (inventory version and policy digest). `synchronize`, the job list, summary and shortlists fill it on the first job and reuse it, so the inventory is read once per pass. Results are the same as before (`test_perf_matching.py`).
- 2026-11-25: Initial write-up from code.
