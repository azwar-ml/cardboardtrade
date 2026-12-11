# Supplier Discovery - Lead quality (names, directories, city, search locale)

> Last verified against code: 2026-12-03

## Purpose
The live runs on 2026-12-02 saved leads with page titles as names, directory pages as companies and the wrong city. These rules fix that. The code is in `extraction.py` (shared with buyer discovery), `workflow.py` and `providers.py`.

## How it works
1. **Company name** (`extraction.company_name`). In order: schema.org Organization/LocalBusiness name, then `og:site_name`, then the page title, then the first heading. A title is split on `|`, en/em dash, middle dot, spaced hyphen or slash, and `: `. Generic parts (Home, Contact, About Us, Category, Listing, bare "FMCG"), taglines ("Leading...", "Deals in...") and bare descriptions ("Packaging Manufacturer") are dropped. Of what is left, the part that matches the web address (the domain name) or holds a company word (Ltd, Pvt, Packages, Industries, Group, LLC, GmbH, BV, srl, Co) wins. If nothing fits, the name stays empty and the lead is skipped with "Cannot establish company identity". Names are un-escaped (`&amp;` becomes `&`), and UTF-8 text that was read as Windows-1252 is repaired. The original title is kept in `page_title` (data and evidence) and the source of the name in `name_source`.
2. **Directory and listing pages** (`extraction.url_exclusion`, `page_exclusion`). One constant, `AGGREGATOR_DOMAINS`, lists known directory sites. A page is also excluded when its address has a listing-style part (`/listings/`, `/category/`, `/directory`, `/search`, `/companies/`), when its title or heading says "Top 100", "list of", "directory", "database" or "companies in", or when it links to 30 or more different outside sites. The search step skips such results before crawling. After crawling, `extract` puts the reason in `page_exclusion` and `validate` rejects the lead. The reason is saved on the job attempt row ("Skipped").
3. **City** (`extraction.find_city`). Order: the schema.org address, then address, footer and contact blocks, then the city named most often on the page. The search query's city is used only when the page names no city (`workflow.validation`). A page that names a different city than the query is skipped with "Does not match city filter"; it is never re-labelled.
4. **Search locale.** `providers.duckduckgo_search(..., region='pk-en')`. Supplier discovery keeps `pk-en`. Buyer discovery passes the country's locale. The locale is part of the saved-result key (the default keeps the old key). SerpApi's DuckDuckGo engine only takes `kl`; there is no `gl` or `hl`.
5. **Charset.** The page fetcher calls `extraction.decode_body(bytes, content_type)` to use the declared charset, then the meta tag, then UTF-8, then Windows-1252.

## Supplier screening

Qualified discovery candidates need evidence of their own packaging manufacture and a Pakistani location. A structured Pakistan address can supply the location, but stated foreign production overrides a Pakistani office. Export and delivery destinations do not count. Production and product cues in Urdu preserve the original source excerpt and map to the existing packaging categories. These candidates still enter the existing review process.

## Tests
`backend/tests/test_discovery_quality.py` (names, directories, city, locale). Related: `test_discovery.py`, `test_automation.py`.

## Offline quality benchmark (2026-12-03)

The [lead quality benchmark](../../../tests/README.md#manual-and-live-scripts-not-run-by-pytest) measures deterministic extraction from synthetic pages, buyer or supplier role, market eligibility, evidence excerpts and duplicate lookups. It runs with providers disabled and uses in-memory SQLite. See the [baseline results](../../../../docs/log/2026-12-03.md#offline-scraper-and-lead-quality-benchmark).
