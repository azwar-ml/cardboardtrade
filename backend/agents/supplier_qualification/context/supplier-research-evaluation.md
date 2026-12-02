# Supplier Qualification — Research and evaluation job

> Last verified against code: 2026-11-29

## Purpose
Run one evaluation of a supplier lead (kind `verification`) or of a market question (kind `market`). It gathers evidence, checks it, optionally asks Gemini, and saves a report for admin review.

## How it works, step by step
1. Admin calls `POST /suppliers/{lead_id}/evaluate` (or `/market/research`). Options: `research`, `search` (needs research), `ai` (default true), up to 3 `source_urls`, and which AI workloads (`supplier`, `market`).
2. `create_job` makes a fingerprint from the lead data, options and AI settings. If an identical job is Queued, Running or Completed, that job is reused. A second active job for the same lead gives 409.
3. `run_job` sets the job to Running and runs a 3-step graph.
4. **collect:** loads the lead's saved sources as evidence. If `research` is on, `research.research` optionally runs a search (up to 4 results, as "search" evidence) and fetches up to 3 pages, one at a time, with robots and domain policy checks. Evidence is saved in `qualification_evidence`.
5. **evaluate:** `verification.verify` produces the rule findings. Then, if AI is on, `gemini.analyze` runs the supplier workload (or market workload for market jobs). A second market AI call runs when prices appear in the text, or a comparison was asked. An "additional" call runs only if enabled and there is a conflict or ambiguous match. Saved price references are collected and compared if a comparison was requested.
6. **persist:** the report is saved and the job becomes Completed.

## Key code
| Where | What |
|---|---|
| `workflow.py:create_job` | Fingerprint and reuse |
| `workflow.py:collect`, `evaluate`, `persist` | The three steps |
| `workflow.py:run_job` | Run and handle failure |
| `workflow.py:queue_tick`, `worker` | Automatic queue |
| `research.py:research` | Search and page fetching |
| `models.py` | `Evidence`, `Claim`, `Extraction`, `PriceReference` |

## Evidence kinds
`supplier` (the lead's own site), `independent`, `official` (secp.gov.pk, fbr.gov.pk, iafcertsearch.org), `search` (snippet only), `submission` (from a website form).

## Data it reads and writes
Reads `discovery_leads`, `discovery_sources`. Writes `qualification_jobs`, `qualification_evidence`, `qualification_prices` (only rule-extracted prices), AI tables. Writes are automatic. The result is marked `admin_approval_required` and nothing changes the lead until an admin reviews it.

## Rules, guards and edge cases
- The automatic queue never searches, fetches pages or calls AI.
- Search needs the shared search-provider budget used by supplier discovery (`duckduckgo_search`). Details are in that module.
- Page fetching only follows permitted public pages, one at a time, with a 90-second handler limit and no retries.
- AI notes never override rule findings and never add prices.
- If the service stops during a job, the job becomes Failed ("Service interrupted" or "Service restarted"). The admin starts a new one.
- Errors are cleaned with `safe_error` before saving.

## Tests
`test_qualification.py` (flow, reuse, evidence rules), `test_automation.py` (queue). Live checks: `verify_qualification_live.py`, `run_real_qualification_demo.py` (manual, real network).

## Change notes
- 2026-11-25: First version of this document.
