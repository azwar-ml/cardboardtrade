# Buyer Discovery — Providers and source policy

> Last verified against code: 2026-12-02

## Purpose
Decides where search results come from and which websites may be opened. It protects the shared search budget and stops the crawler from visiting sites nobody approved.

## How it works, step by step
1. An admin saves settings or starts a job. `control.py:blockers` lists every reason the run cannot go ahead.
2. In "seeds" mode there is no search. The admin gives up to 20 public URLs and only those are read.
3. Otherwise `providers.py:queries_for` builds 1 to 3 search texts. Normal mode adds exclusions (packaging supplier, carton manufacturer, packaging machinery) so packaging sellers are not returned. International mode builds importer, fulfillment and bulk-purchasing queries.
4. The `provider` setting picks the search service:
   - `searxng`: `searxng_search` calls the private SearXNG server (10 second timeout, no redirects, 1 MB limit, first 20 results). No SerpApi allowance is used.
   - `duckduckgo`: calls `duckduckgo_search` from supplier discovery (DuckDuckGo through SerpApi). It counts against a shared allowance. Repeated queries come from a cache and cost nothing.
5. If a search fails, the loop stops. There is no retry and no switch to another provider.
6. Result URLs are cut to one per website. With the "allowlist" policy, only sites in `allowed_domains` pass. With "public", any site passes.
7. At most `max_pages` (1 to 10) pages are opened, one at a time, with a Crawlee crawler. Each page goes through `permitted_page` (the supplier discovery safety check) and then `extract` (supplier discovery HTML extraction).
8. Directory-style titles ("directory", "top 10", "list of companies") are dropped when the only preferred source is company websites.

## Key code
| Where | What |
|---|---|
| `providers.py:searxng_endpoint` | Accepts only a plain http/https URL with no user, password, query or fragment |
| `providers.py:searxng_search` | Calls SearXNG and trims results |
| `providers.py:queries_for` | Builds search texts |
| `providers.py:research_buyer` | Search, filter, crawl, extract |
| `control.py:blockers` | List of reasons a run is blocked |
| `control.py:preview` | Dry-run view used by `POST /preview` |
| `workflow.py:live_enabled` | Reads `BUYER_DISCOVERY_LIVE_ENABLED` |
| `workflow.py:execute` | Runs the research step through a one-node LangGraph |

## Data it reads and writes
- Reads the shared search ledger (used count, limit, pause reason) from supplier discovery.
- Writes the job stage and a running report through `progress.py` (see the job lifecycle file).
- Nothing is saved as a lead here. Leads are saved later in `jobs.py`.

## Rules, guards and edge cases
- Live buyer research is off by default. `POST /jobs` returns 403 until `BUYER_DISCOVERY_LIVE_ENABLED=1`. The blocker list also includes this switch, so seeds mode is blocked too when live is off.
- A run also needs `authorization_confirmed=true` in the request.
- Allowlist policy with no domains is a blocker.
- Country and industry are required.
- `max_queries` cannot be above `search_budget`.
- For SerpApi, the run is blocked if the shared allowance is paused or too low.
- `workflow.py` is used by `api.py`, `control.py`, `jobs.py`, `management.py` and `scheduler.py`. It is not dead code. It has one step and no branches, so the graph adds little. Unclear if more steps are planned.

## Tests
`test_buyer_discovery.py`, `test_buyer_v2.py` and `test_buyer_management.py` cover this area. I did not confirm which test covers the SearXNG size limit.

## Change notes
- 2026-11-25: First written from the current code.
- 2026-12-02: queries are built from buyer segments; search locale follows the country; aggregator results are dropped. See [lead-quality.md](lead-quality.md).
