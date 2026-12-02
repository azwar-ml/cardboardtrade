# Supplier Discovery — Scheduling, pause, resume and cancel

> Last verified against code: 2026-11-29

## Purpose
Lets discovery run on its own at a set interval, and lets an admin pause, resume or cancel it safely.

## How it works, step by step
1. A single row (id 1) in `discovery_schedule` holds: enabled, interval in seconds (60 to 30 days), filters, next run time, last job, last error.
2. On first use the row is created from env vars (`DISCOVERY_SCHEDULE_SECONDS` etc.). If unset, the schedule is disabled and the interval defaults to 48 hours.
3. `scheduler()` (started in `main.py`) calls `scheduler_tick()` every 5 seconds.
4. `scheduler_tick` does nothing in recovery mode. Otherwise it: imports website "Selling request" enquiries as leads; refreshes the free SerpApi account check (at most hourly) if enabled; stops if disabled or blocked; stops if the next run is not due or another job is active; else creates a "Scheduled" job, sets the next run time, advances the rotation, and runs the job.
5. Rotation: if `rotation_enabled`, each run uses the next of 12 fixed product/city/keyword sets (Lahore, Karachi, Faisalabad, etc.) in `ROTATION`. The position is kept as `_rotation_cursor`.
6. `POST /schedule` saves settings. Enabling checks the search provider is ready and that a product, city or keywords is set (not needed with rotation). If the operations policy table exists, `enforce_configuration` must also approve, and only an active admin may enable.
7. `POST /schedule/pause` sets enabled to false. `POST /schedule/resume` re-checks the provider and credits, then enables. If no filters are set and the provider is ready, resume switches on rotation.
8. `POST /jobs/{id}/cancel` marks the job Cancelled, then stops it: closes open sockets and cancels the task.

## Key code
| Where | What |
|---|---|
| `scheduling.py:schedule_status` | Computes status: Disabled, Blocked, Waiting for active job, Scheduled |
| `scheduling.py:save_schedule` | Saves and logs a change |
| `scheduling.py:ROTATION`, `rotating_criteria` | The 12 rotating searches |
| `workflow.py:scheduler_tick`, `scheduler` | The loop |
| `api.py:effective_schedule` | What the screen sees (runtime state) |
| `control.py:Control`, `JobCancelled` | Cancel signal for crawler threads |
| `workflow.py:scheduler_runtime` | Last tick, last success, last error |

## Data it reads and writes
Writes `discovery_schedule`, `discovery_jobs`, `discovery_activity` ("Recurring discovery configured" with before and after values). Reads `discovery_leads` and `discovery_sources` for rechecks.

## Rules, guards and edge cases
- Runtime state shown to the admin: `Suspended — Recovery Mode`, `Unavailable` (scheduler task not running or last tick failed), `Disabled`, `Paused` (blocked by setup or credits), `Running`.
- Recovery mode (`CARDBOARD_RECOVERY_MODE=1`) means no recurring work at all.
- If a job is still active when due, the due time is kept and tried again later.
- A failed tick is logged without secrets and the loop continues.
- Rechecks of known suppliers happen after 7 days and cost no extra search.
- Pausing does not stop a job already running; use cancel for that.
- Unclear: the scheduler runs the job inside its own loop, so a long job delays the next tick. Only one job can run at a time anyway.

## Tests
`test_scheduler_runtime.py` and `test_automation.py`.

## Change notes
- 2026-11-25: First written from the code.
