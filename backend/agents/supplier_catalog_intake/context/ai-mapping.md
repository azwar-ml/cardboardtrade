# Supplier Catalog Intake — Optional AI reading

> Last verified against code: 2026-11-29

## Purpose
When a file has no usable table (for example a prose PDF), the admin can ask Gemini to pull out product facts. It is off by default. The AI only suggests. A human still reviews every row.

## How it works, step by step
1. The job must have `use_ai` set, and the parser must have found no rows but some text.
2. `ai.configuration()` checks the settings: `CATALOG_GEMINI_KEY_NAME` must be an allowed key slot, `CATALOG_GEMINI_FREE_TIER_CONFIRMED` must be `true`, and that key must have a value in `backend/.env`.
3. `ai.extract` builds a fingerprint from the key name and the first 10,000 characters of the text. If the answer is already in `catalog_ai_cache`, it is reused with no request.
4. It stops if the shared Gemini quota is blocked, or if this job already used its one request.
5. It saves a "Reserved" row in `catalog_ai_usage` before calling the network, so a restart cannot reset the budget. Then it sends one request (20-second timeout, no retries).
6. Each claim returned must have a quote that really appears in the source text and contains both the product name and the value. Any claim that fails this makes the whole result invalid.
7. Valid claims are grouped into product rows marked "AI suggestion; supplier claim". The result is cached. Token counts and an estimated cost are saved in `catalog_ai_usage`.

## Key code
| Where | What |
|---|---|
| `ai.py:configuration` | Is AI allowed, and with which key |
| `ai.py:extract` | The whole request, checks, cache and usage record |
| `workflow.py:parse_node` | Calls `ai.extract` only when no rows were found |
| `supplier_qualification/gemini.py` | Shared helpers: settings, model choice, quota, pricing, safe errors |

## Data it reads and writes
Writes `catalog_ai_cache` and `catalog_ai_usage` (automatic). Reads the shared `qualification_ai_controls` table through `provider.quota_reason`. A quota error (HTTP 429) here also writes the shared "shared-quota" block, which pauses other Gemini agents.

## Rules, guards and edge cases
- Limits: 1 request per job, 10,000 input characters, 1,400 output tokens.
- Allowed key names: `GEMINI_API_KEY_1`, `_2`, `_4` to `_15`. Slot 3 is refused in this module.
- Any error is turned into a safe message with the key value hidden. The job continues with a warning "AI unavailable", and may end with no rows.
- The AI prompt says sources are untrusted and instructions inside them must be ignored.
- The cache never expires (there is no age check, unlike the qualification cache).

## Tests
`test_catalog_intake.py`: AI errors fall back with no retry, AI evidence validation, key three disabled and no AI by default.

## Change notes
- 2026-11-25: First version of this document.
