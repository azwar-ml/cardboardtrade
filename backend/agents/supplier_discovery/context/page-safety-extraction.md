# Supplier Discovery — Page safety and extraction

> Last verified against code: 2026-12-02

## Purpose
Download supplier web pages without being tricked into reaching private networks, then read basic company facts from them without guessing.

## How it works, step by step
1. `permitted_page(url, allowed_hosts, robots_cache)` is called for each URL.
2. `resolve_public` checks the address: http or https only, no username or password, standard ports only, and every DNS answer must be a public internet address.
3. If an allowlist is given, the host must be on it.
4. It fetches `/robots.txt` once per site. 404 means allowed. Any other non-200 means "cannot establish permission" and the page is skipped. If robots.txt disallows the page, it is skipped.
5. It waits at least 1 second between requests (more if robots.txt asks). A delay over 60 seconds is refused.
6. `fetch` connects straight to the checked IP address (so DNS cannot change in between). Redirects are not followed blindly; each new address goes through all the checks again.
7. Pages over 2 MB, non-HTML pages, and HTTP 401/403/429 are rejected.
8. `extract(html, url)` reads the page with BeautifulSoup: JSON-LD organization data first, then page title, email and phone links, city, and product words. It also saves short quotes as evidence and a text excerpt (12,000 characters).
9. `validate(data, filters)` rejects weak results.

## Key code
| Where | What |
|---|---|
| `safety.py:resolve_public` | Public-address check |
| `safety.py:fetch` | Pinned-IP download with redirect and size limits |
| `safety.py:permitted_page` | robots.txt, delay, allowlist, content type |
| `control.py:Control` | Lets cancel close open connections |
| `extraction.py:extract` | Reads facts; label `deterministic-html-v1` |
| `extraction.py:validate` | Accept or reject with a reason |

## Data it reads and writes
No tables of its own. Results go to the job workflow, which saves them (see job-graph.md). Evidence is kept inside `discovery_sources.evidence`.

## Rules, guards and edge cases
- Extraction is plain rules, not AI. Fixed lists: 10 Pakistani cities and 9 product words.
- A lead needs: a company name of 3+ characters (not "Home", "About us", etc.), at least one product word, and "Pakistan" in the page text. Otherwise the reason is "Insufficient evidence of a named Pakistani packaging business".
- Optional city/product filters must match. Product words need not be next to each other.
- The workflow also requires text showing manufacturing ("manufactur", "factory", "producer").
- `extract(..., international=True)` adds country, contact link and description. This job does not use it; other agents may.
- Buyer Discovery and Supplier Qualification reuse `extract` and `permitted_page`; Catalog Intake and Buyer Discovery reuse the safety code.
- The User-Agent is `CardboardSupplierDiscovery/1.0`.
- Plain `http` pages are fetched over an unencrypted connection to the checked IP. HTTPS uses normal certificate checks.

## Tests
`test_discovery.py` covers safety and extraction. Unclear which edge cases (mixed DNS answers, robots delay) are covered.

## Change notes
- 2026-11-25: First written from the code.
- 2026-12-02: name, city and directory rules changed; see [lead-quality.md](lead-quality.md).
