# Supplier Qualification — Gemini gateway (shared AI layer)

> Last verified against code: 2026-11-29

## Purpose
`gemini.py` and `gemini_schemas.py` are the one shared door to Google Gemini. They choose the key and model, protect against quota and cost overruns, keep a usage record, and check that the AI only returns facts that are quoted from real evidence. Many agents use them, although the files live in the qualification folder.

## How it works, step by step
1. Settings come from `backend/.env`, read fresh each time with `dotenv_values` (`gemini.settings()`). They are not environment variables of the process.
2. A caller picks a "workload". Each workload has a fixed key slot (see table below).
3. `select_model` asks the API for its model list. It keeps only Flash-Lite models that support `generateContent`. If `GEMINI_MODEL` is set it must be in that list. Only models with known free-tier pricing in `FREE_TIER_PRICING` are allowed. Otherwise the cheapest known model is chosen (prefers `gemini-3.5-flash-lite`). `resolve_model` caches the choice for 6 hours.
4. `analyze` (used by qualification) takes a lock (`PROVIDER_LOCK`) so one request runs at a time. It checks key, quota block, previous failure and cache. Then it shrinks the evidence to fit 10,000 bytes, builds the prompt, and calls `reserve_request`.
5. `reserve_request` writes a "Reserved" usage row first. It refuses if quota is blocked, the job already used 3 requests or the byte/token budget, the workload already ran for this job, or the worst-case cost is over `QUALIFICATION_MAX_JOB_USD`.
6. One request is sent (20-second timeout, no retries, temperature 0, minimal thinking, JSON output).
7. The answer is read with `gemini_schemas.parse`, then `validate_evidence` checks every claim quote exists in the evidence and contains the value. Prices must match source URL, quote and date.
8. Good results are cached (7 days) in `qualification_ai_cache`. Usage and an estimated cost are saved in `qualification_ai_usage`.

## Key code
| Where | What |
|---|---|
| `gemini.py:WORKLOADS` | Workload to key slot map |
| `gemini.py:settings`, `credential`, `api_version` | Reads `backend/.env` |
| `gemini.py:select_model`, `resolve_model` | Model choice and 6-hour cache |
| `gemini.py:quota_reason`, `provider_failure`, `reviewed_after` | Shared quota block and how to clear it |
| `gemini.py:reserve_request` | Per-job request, token and cost limits |
| `gemini.py:analyze`, `analyze_workload` | The full qualification call |
| `gemini.py:validate_evidence` | Quote checking |
| `gemini.py:probe` | One-request key test per workload |
| `gemini.py:safe_error`, `record`, `configuration` | Hide secrets, usage record, config summary |
| `gemini_schemas.py:schema`, `instructions`, `parse` | Flat output formats and conversion |

## Key slots
| Workload | Key | Used for |
|---|---|---|
| supplier | `GEMINI_API_KEY_1` | Supplier facts, contradictions, credibility |
| market | `GEMINI_API_KEY_2` | Product specs and price evidence |
| additional | `GEMINI_API_KEY_3` | Extra review of conflicts. Only if `QUALIFICATION_ADDITIONAL_AI_ENABLED=true` and a reason exists |

## Who imports it
| Module | How it uses it |
|---|---|
| `supplier_qualification` (`workflow.py`, `research.py`, `api.py`) | Full `analyze`, `safe_error`, `configuration`, `quota_reason` |
| `supplier_catalog_intake/ai.py` | Own key setting `CATALOG_GEMINI_KEY_NAME`, shared quota, model, pricing |
| `supplier_stock_monitor/ai.py` | Own key setting `STOCK_GEMINI_KEY_NAME`, same shared helpers |
| `buyer_intent/ai.py` | `credential('supplier')`, so key 1 |
| `buyer_discovery/ai.py` and `providers.py` | Key 1 (`'supplier'`), and `safe_error` |
| `buyer_matching/ai.py` | `credential('supplier')`, so key 1 |

## Data it reads and writes
Writes `qualification_ai_cache`, `qualification_ai_usage`, `qualification_ai_controls` (quota block, failures, probes, model cache). Other agents write the same shared "shared-quota" control when they get a 429.

## Rules, guards and edge cases
- **Quota block:** any 429 or "quota exceeded" error writes `shared-quota`. Then all workloads in all agents are paused. It clears only when `GEMINI_QUOTA_REVIEWED_AT` in `.env` is later than the failure time and not in the future.
- **Cost:** only free-tier-eligible Flash-Lite models are used. Cost shown is an estimate from token counts at published prices (checked 2026-11-17 per the code comment).
- **Secrets:** `safe_error` replaces key values and anything like `AIza...` with `[REDACTED]`.
- A failed key and model combination is remembered, and not retried until the quota-review time passes.
- The extra "additional" job is skipped unless enabled and given a reason.
- Output formats are flat (all text fields), because the provider decoder handles simple schemas best. Rich checking is done afterwards in Python. Category names are normalized (for example "country" becomes "address").
- For market output, a price becomes a price reference only if description, amount, currency, pieces per unit and channel are all filled. Otherwise it stays as a note.
- The `probe` function sends one tiny request per workload per campaign (`three-workloads-v2`) to test a key. The second and third keys only run if key 1 passed.

## Tests
`test_gemini_workloads.py` and `test_flat_gemini_schemas.py`. Live scripts `verify_gemini_workloads_live.py` and `verify_flat_extraction_live.py` call the real API and are manual. The stock monitor, buyer agents and catalog tests also use the shared helpers (not checked in detail).

## Change notes
- 2026-11-25: First version of this document.
