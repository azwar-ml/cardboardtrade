# Buyer Discovery — Job lifecycle

> Last verified against code: 2026-11-29

## Purpose
Explains how one research job moves from "Queued" to a final status, and what it records.

## How it works, step by step
1. A job starts from `POST /jobs` (trigger "Manual") or from the scheduler (trigger "Scheduled"). A row is added to `buyer_discovery_jobs` with status Queued. A database rule allows only one Queued or Running job at a time, so a second one gets a 409.
2. `jobs.py:run_job` claims the job by changing Queued to Running in one write transaction. If it is not Queued, it exits.
3. It records the shared search count, then checks blockers again.
4. It runs `workflow.execute` with a timeout (`timeout_seconds`, default 180).
5. If AI is requested, `ai.enrich` runs once (see the candidate file).
6. For each fetched page it builds a candidate and applies filters: city, country, industry, excluded industries, and "buyer type is not uncertain". A page that fails becomes an "Excluded" decision with a reason. The country is the page field, else the website's country-code domain, else the one country named in the page text (`geography.infer_country`). If no single country is found the reason is "Unknown geography", and the page is excluded (never eligible). All jobs stop after `lead_limit` (default 10).
7. Passing candidates are saved with `storage.py:save_lead`. A source key of `public:<url>` stops the same page being saved twice.
8. Final status:
   - `Completed`: no errors and nothing excluded.
   - `Completed with warnings`: errors or exclusions exist.
   - `Failed`: errors and no page retrieved, or every query failed.
   - `Partially completed`: an exception happened after some pages were retrieved.
9. The report (queries, pages, rejected sources, decisions, errors, search count before and after, provider) is saved in `buyer_discovery_job_reports`.

## Key code
| Where | What |
|---|---|
| `jobs.py:run_job` | The whole job |
| `progress.py:stage` | Sets the stage text and adds an activity row |
| `progress.py:snapshot` | Saves the running report |
| `scheduler.py:recover` | Fails jobs left over after a restart |
| `api.py:start` | Creates a manual job |

## Data it reads and writes
- Writes `buyer_discovery_jobs`, `buyer_discovery_job_reports`, `buyer_discovery_activity`, `buyer_discovery_leads`, `buyer_discovery_sources`.
- Leads are created automatically but always wait for a human review.

## Rules, guards and edge cases
- No retries. A failed job needs a new run.
- If the server restarts mid-job, the job is marked Failed ("Service restarted; no automatic retry").
- `run_job` is plain (not async) code. It calls `asyncio.run`, so it must run in a thread (the scheduler uses `asyncio.to_thread`; FastAPI runs background functions in a thread).
- The industry check for normal jobs only knows these words: food, fmcg, beverage, pharmaceutical, textile, electronics, consumer goods. For other industries no industry filter is applied.
- Unclear: for normal jobs the code sets the lead status to "Pending Review" after saving, which may undo "Duplicate".
- The `failed` and `skipped` columns on the jobs table are never updated.

## Tests
`test_buyer_discovery.py` and `test_buyer_v2.py`. Timeout and restart cases: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
