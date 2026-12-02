# Supplier Discovery — Search providers and quota

> Last verified against code: 2026-11-29

## Purpose
Automatic discovery needs web search. The only provider is DuckDuckGo, reached through the paid SerpApi service. Each search costs a credit. This part protects those credits with a local budget, a cache, and a free account check before every paid search.

## How it works, step by step
1. A job or preview builds a query: "Pakistan packaging manufacturer" plus product, city and keywords (repeated words removed, 600 characters max). See `query_for`.
2. The query is hashed and looked up in the cache (kept inside the budget record). A fresh hit means no new search and no credit.
3. If not cached, a free call to SerpApi `account.json` reads the account (`check_account`). If the account cannot be verified, the search is blocked.
4. `credit_pause_reason` decides if research must pause (see rules below).
5. If allowed, the budget `used` count goes up by 1 and the query is marked as attempted BEFORE the paid request is sent. So timeouts and cancels still count.
6. The paid search runs (engine `duckduckgo`, region `pk-en`, safe search on, up to 50 results). Ads are dropped. Up to 50 organic results are kept and cached.
7. A "Search accounting" row (requests 0 or 1, cache hit or miss) is written to `discovery_activity`.

## Key code
| Where | What |
|---|---|
| `providers.py:credential` | Gets `SERPAPI_API_KEY` from env, else from `backend/.env` |
| `providers.py:configuration` | Reads all `DISCOVERY_*` settings and setup errors |
| `providers.py:duckduckgo_search` | The full search with cache and budget |
| `providers.py:check_account`, `verify_account` | Free account check and save |
| `providers.py:read_ledger`, `write_ledger` | Budget record in the `settings` table |
| `providers.py:credit_pause_reason` | Decides if research is paused |
| `providers.py:observe_account` | Resets usage after a confirmed SerpApi renewal |
| `providers.py:preview_search` | Cost estimate without searching |
| `providers.py:fingerprint` | Hash of the key; ties the budget to one key |
| `diagnostics.py:describe_job` | Job summary: requests used, queries, skip reasons |

## Data it reads and writes
- Writes one `settings` row: key `discovery.duckduckgo.<key hash>.budget`. It holds used count, cache, last account details and renewal date.
- Writes `discovery_activity` ("Search accounting"), `discovery_search_results`, and `discovery_provider_check` (via `workflow.record_provider_check`).
- All automatic. No human review of budget writes.

## Rules, guards and edge cases
- Local limit: `DISCOVERY_MONTHLY_SEARCH_LIMIT` (default 20, max 250). At the limit, research pauses.
- Reserve: `DISCOVERY_RESERVED_SEARCHES` (default 50). If SerpApi says fewer searches are left than this, research pauses. Note the default reserve (50) is larger than the default local limit (20); whether this is intended is unclear.
- Pause also happens if the SerpApi account is not "Active".
- Usage resets only when SerpApi shows a NEW renewal date after the old cycle ended. A new calendar month does not reset it.
- Cache lasts `DISCOVERY_SEARCH_CACHE_SECONDS` (default 21600 = 6 hours; the code forces at least 6 hours and at most 7 days).
- A query tried recently with no saved results is in "cooldown" and is refused, so a failed attempt is not repeated for money.
- No automatic retries. Errors 401/403 (bad key), 429 (quota; pauses research), other codes, response over 2 MB, and invalid data all become `SearchError`.
- The API key is redacted in logs (`RedactCredentials`). Provider error text is never shown, because it may contain the key.
- `DISCOVERY_TEST_MODE=1` blocks live calls unless a mock transport is used.
- Account monitoring (`monitor_account` in `workflow.py`) refreshes the free account check at most hourly while the schedule is enabled.
- Buyer Discovery and Supplier Qualification call the same `duckduckgo_search`, so they share this budget.

## Tests
`test_discovery.py` covers search and budget. Whether every pause case is tested is unclear.

## Change notes
- 2026-11-25: First written from the code.
