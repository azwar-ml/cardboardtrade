# Buyer Discovery — Scheduler

> Last verified against code: 2026-11-25

## Purpose
Runs a buyer research job on a repeating timer, only when an admin has allowed it.

## How it works, step by step
1. At start-up, `main.py` calls `recover` and then `register(app)`.
2. `recover` marks every job still Queued or Running as Failed ("Interrupted") and writes an activity row. It does not retry.
3. `register(app)` starts one background task, `worker`, and keeps it in `app.state.buyer_scheduler_task`. If a live task already exists, it is reused.
4. `worker` loops: run `tick` in a thread, run the job if one was claimed, then wait 5 seconds. Errors go to `runtime['last_error']` and the loop continues.
5. `tick` opens a write transaction (`BEGIN IMMEDIATE`). This is the SQLite claim: only one process can claim at a time.
6. It stops quietly if the schedule is off, if `next_run_at` is empty (it then sets it), if the time has not come, or if a job is already active.
7. It runs `readiness`. This fails if live is off, the provider is missing, the allowlist is empty, the budget is too low, or the shared allowance is paused. It also fails if `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED` is not `1`.
8. If blocked, it writes "Schedule blocked" once per reason, moves `next_run_at` to the next interval, and does nothing else.
9. If clear, it adds a "Scheduled" job as Queued, moves `next_run_at` forward, and hands the job to `run_job`.

## Key code
| Where | What |
|---|---|
| `scheduler.py:register` | Starts the worker |
| `scheduler.py:worker` | Loop |
| `scheduler.py:tick` | Claim and decide |
| `scheduler.py:readiness` | Reasons not to run |
| `scheduler.py:recover` | Restart cleanup |
| `scheduler.py:runtime` | In-memory status (last tick, last error, active jobs) |

## Data it reads and writes
- Reads and writes `buyer_discovery_schedule` (one row: enabled, interval, filters, next run, last job, last error).
- Writes `buyer_discovery_jobs` and `buyer_discovery_activity`.

## Rules, guards and edge cases
- No catch-up. If the server was off, missed runs are skipped.
- No automatic retries after a failure.
- The schedule is off by default. Resume needs the admin role, the authorization switch, scheduled mode and the operations check.
- Saving a new interval while the schedule is on moves the next run time.
- Tests can pass their own `check` into `tick`. The authorization switch is only enforced for the real `readiness` check.

## Tests
`test_buyer_scheduler.py`.

## Change notes
- 2026-11-25: First written from the current code.
