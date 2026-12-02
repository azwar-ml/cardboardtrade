# Supplier Discovery — The research job

> Last verified against code: 2026-11-29

## Purpose
One research job runs six steps in a fixed order. It is built with LangGraph (a small library that runs steps in order). There is no checkpoint store; progress is saved as plain rows in SQLite.

## How it works, step by step
1. `POST /jobs` (admin) checks the request (`research_scope`), then `create_job` inserts a `discovery_jobs` row with status Queued. FastAPI then runs `run_job` in the background. The scheduler can also create jobs (trigger "Scheduled").
2. Only one job may be Queued or Running at a time (a unique database index). A second start returns 409.
3. `run_job` sets status Running and runs the graph:
   - **search**: In automatic mode, runs the SerpApi search, then filters each result (bad URL, repeat domain, social/marketplace/directory site, no packaging words, listing pages, not on the allowlist, page limit, crawled within 7 days). Kept URLs are queued; each result gets a row in `discovery_search_results`. Scheduled jobs also add up to 20 old suppliers due for a 7-day recheck. Seed and manual modes use the given URLs.
   - **crawl**: Visits queued URLs one at a time using Crawlee (`BasicCrawler`, no retries). Failures are logged in `discovery_attempts`.
   - **extract**: Reads company facts from each page.
   - **validate**: Skips pages without enough proof (see page-safety-extraction.md), without manufacturer evidence, or missing the keywords.
   - **deduplicate_and_save**: Calls `save_lead` for each accepted page (see lead-review.md).
   - **finish**: Counts attempts and sets the job to Completed, or Failed if there were failures and no successes.
4. Each step calls `stage()`, which updates the job stage and writes an activity row, so the screen shows live progress.

## Key code
| Where | What |
|---|---|
| `workflow.py:graph` | Builds the six-step chain |
| `workflow.py:create_job`, `run_job` | Start and run a job |
| `workflow.py:search`, `crawl`, `extraction`, `validation`, `persist`, `finish` | The steps |
| `workflow.py:cancel_job` | Cancels (see scheduling-pause-resume.md) |
| `workflow.py:recently_researched` | 7-day cooldown check |
| `api.py:research_scope` | Checks the request before a job starts |

## Data it reads and writes
Writes `discovery_jobs`, `discovery_search_results`, `discovery_attempts`, `discovery_activity`, `discovery_sources`, `discovery_leads`. Leads are saved as "Pending Review"; a human reviews them later.

## Rules, guards and edge cases
- Modes: `automatic` (search), `manual` (admin gives URLs), `seeds` (configured URLs). Automatic cannot be mixed with URLs.
- Automatic jobs started by hand need `external_search_confirmed` true, or the API returns 403 (the admin accepts a possible credit cost).
- Manual URLs not on the allowlist need `source_permission_confirmed`.
- If search hits the credit pause, the job ends as `Paused` (stage "Credit protection") and the budget is flagged.
- Other errors end the job as `Failed` with the message. A server stop marks it Failed ("Service stopped"). At restart, `main.py` marks leftover Queued/Running jobs Failed.
- Final counts: found = Successful, duplicates = Duplicate, plus failed and skipped.
- "Completed" does not mean new suppliers were found; `found` can be 0.

## Tests
`test_discovery.py`, `test_scheduler_runtime.py`, `test_automation.py`.

## Change notes
- 2026-11-25: First written from the code.
