# Buyer Intent — Change detection

> Last verified against code: 2026-11-25

## Purpose
When a buyer message or RFQ changes and is analysed again, this part records what changed, so staff do not have to compare by eye.

## How it works, step by step
1. A source changes (for example the buyer corrects a quantity). Its version fingerprint changes, so a new job can be queued. The same source version with the same settings never creates a second job.
2. When `service.py:run` finishes the new analysis, it looks for the previous assessment of the same source.
3. It builds a table of requirement values for the old and new assessment: field name to a list of value and unit pairs. It also compares the RFQ lifecycle state.
4. For every field whose values differ, it adds one row to `buyer_intent_changes` with the old value, the new value, and the evidence from the new assessment.
5. `GET /changes` lists the last 200 changes the user is allowed to see. `GET /signals/{id}` shows changes for that assessment.

## Key code
| Where | What |
|---|---|
| `service.py:run` | Compare and save changes |
| `service.py:enqueue` | Skips a source version already analysed with the same settings |
| `service.py:stale` | Marks old results when source or settings moved on |
| `api.py:changes` | List changes |

## Data it reads and writes
- Writes `buyer_intent_changes`. Reads the previous assessment payload and snapshot.
- Automatic. No human step.

## Rules, guards and edge cases
- Only requirement values and lifecycle are compared. Category, missing fields and priority changes are not compared.
- If the source changes while a job is running, the job fails with "Source changed during analysis; enqueue current version".
- A result is "stale" if the source version or the settings fingerprint no longer matches. Stale results cannot be reviewed, handed off, or given follow-up actions until re-analysed. Summary counts show them separately.
- Changes are shown only for assessments the user can see.
- Unclear: a source analysed for the first time creates no change rows, because there is nothing to compare.

## Tests
`test_buyer_intent.py`. Which change cases are covered: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
