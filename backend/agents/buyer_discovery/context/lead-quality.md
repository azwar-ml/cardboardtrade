# Buyer Discovery - Lead quality (queries, locale, directories, industry tags)

> Last verified against code: 2026-12-02

## Purpose
Live runs returned packaging sellers, directory pages and wrong industry tags. These rules fix that. Code: `providers.py`, `candidates.py`, `jobs.py`, plus the shared page check in supplier discovery `extraction.py`.

## How it works
1. **Queries** (`providers.queries_for`, `build_query`, `segments_for`). Each query is: a buyer segment + city + country + the user's keywords, then seller exclusions (`-"packaging manufacturer" -"packaging supplier" -"carton manufacturer" -"corrugated box manufacturer"` plus the job's excluded industries). Segments come from the chosen buyer type, then the chosen industry (unless it is the generic "bulk packaging buyers"), then defaults: food manufacturer, e-commerce brand, 3PL fulfillment center, FMCG distributor, beverage producer, retail chain, cosmetics brand, consumer electronics brand. Up to `max_queries` (at most 3) segments are used. Keywords go into every query. The product is not put in the query, because that returned sellers.
2. **Locale.** `providers.locale_for(country)` gives the DuckDuckGo `kl` value (UAE `ae-en`, Saudi `sa-en`, Qatar `qa-en`, Kuwait `kw-en`, Bahrain `bh-en`, Oman `om-en`, USA `us-en`, Germany `de-de`, Netherlands `nl-nl`, France `fr-fr`, Italy `it-it`, Spain `es-es`, Poland `pl-pl`, other EU countries their own code; no locale means `wt-wt`). It is passed to the shared search as `region=`.
3. **Directories.** Search results on known aggregator sites or listing-style addresses are dropped and written to `metrics.sources_rejected`. A fetched page whose evidence carries `page_exclusion` is refused in `candidates.from_evidence`; the reason shows in the job report `decisions` ("Excluded").
4. **Industry tag** (`candidates.INDUSTRY_KEYWORDS`, `industry_scores`, `best_industry`). Explicit keyword sets: cosmetics, pharmaceutical, electronics, fulfillment and logistics, beverages, food, fmcg, textile, ecommerce, retail. The label with the most keyword hits on the page wins; a tie goes to the earlier set. In international mode a page that is mainly 3PL or fulfilment (2 or more hits) gets buyer type "3PL fulfillment center", never "Packaging wholesaler".

## Tests
`backend/tests/test_discovery_quality.py`. The old query tests in `test_buyer_v2.py`, `test_buyer_management.py` and `test_export_quotes.py` were updated for the new queries.

## Offline quality benchmark (2026-12-03)

The [lead quality benchmark](../../../tests/README.md#manual-and-live-scripts-not-run-by-pytest) measures deterministic extraction from synthetic pages, buyer or supplier role, market eligibility, evidence excerpts and duplicate lookups. It runs with providers disabled and uses in-memory SQLite. See the [baseline results](../../../../docs/log/2026-12-03.md#offline-scraper-and-lead-quality-benchmark).
