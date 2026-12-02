# Supplier Catalog Intake — Worker and restart recovery

> Last verified against code: 2026-11-29

## Purpose
Run queued imports one at a time in the background, and survive a server restart without losing review decisions.

## How it works, step by step
1. At startup `backend/main.py` runs `migrate_catalog()`, then `recover_catalog()`, then starts `catalog_worker()` as a background task. It is cancelled at shutdown.
2. `recover()` sets every job in "Processing" back to "Queued" (stage "Recovered after restart").
3. `worker()` loops. If the controls are not paused, it takes the oldest "Queued" job and calls `run_job`. If none, it sleeps 1 second.
4. `run_job` moves the job from Queued to Processing (only if still Queued), then runs a small LangGraph with two steps: `parse` and `validate`.
5. `parse_node` reads the stored file (90-second limit) or crawls the web page (95-second limit, one page at a time, only permitted public pages), and may call optional AI.
6. `validate_node` opens one transaction. It checks the job is still Processing (so a cancel wins), deletes old rows for the job, normalizes every row, checks duplicates and source blockers, inserts rows as "Needs Review", and sets the job to "Needs Review".
7. If anything fails, the job becomes "Failed" with a safe message (no file paths). The admin can retry.

## Key code
| Where | What |
|---|---|
| `workflow.py:worker` | The loop |
| `workflow.py:run_job` | Claim a job, run it, handle failure |
| `workflow.py:recover` | Requeue interrupted jobs |
| `workflow.py:parse_node`, `validate_node` | The two steps |
| `api.py:job_action` | Cancel, retry, remap |

## Data it reads and writes
Writes `catalog_jobs` (status, stage, error, parsed_count, warnings), `catalog_rows`, `catalog_audit`. Reads `catalog_controls`, `vendors`.

## Rules, guards and edge cases
- Only one job runs at a time.
- Retry and remap are refused if any row already has a decision other than Needs Review or Correction Requested, or if the job is active. Reviewed imports must be replaced by a new source.
- Cancel only works on Queued or Processing jobs. A cancelled job's late results are dropped.
- Writing rows is one transaction, so a crash during parsing leaves no half-written rows.
- Demo rows: `demo_allowed()` is true only if `CATALOG_ALLOW_DEMO_INPUT=true` and the database folder name starts with `.qa-`.
- The worker loop has no error catch around it. An unexpected error outside `run_job` (for example a database error) could end the worker task. Unclear whether this was intended.

## Tests
`test_catalog_intake.py`: cancel, recover and decision guards.

## Change notes
- 2026-11-25: First version of this document.
