# Supplier Qualification — Price comparison

> Last verified against code: 2026-12-01

## Purpose
Given a wanted product (specification, quantity, currency), find saved price references that truly match it, and show a price per piece and a range.

## How it works, step by step
1. The caller sends a `CompareRequest`: specification (type, size, material, flute, ply, printing, finishing), quantity, currency (default PKR), channel (default wholesale), price kind (default advertised), and up to 20 sourced exchange rates. Routes: `POST /market/compare`, or inside a market job.
2. `comparison.compare` loads each saved reference, newest first, and skips repeats (same URL, spec, currency, channel and so on).
3. A reference is **excluded**, with reasons, if: any specification field is missing or different (compared ignoring case and spaces), the channel or price kind differs, the MOQ is unknown, the quantity is below the MOQ or outside the price tier, or a needed exchange rate is missing.
4. Matching references get a price per piece (amount divided by pieces per unit, times any exchange rate) and a "known total per piece" that adds shipping, tax and other costs (treated as totals for the whole order). Missing cost parts are listed.
5. The result is "Comparable Data Available" if at least 2 prices match, else "Insufficient Comparable Data". The range is low to high. With 3 or more prices, any price under half or over double the median is marked unusual.

## Key code
| Where | What |
|---|---|
| `comparison.py:compare`, `compare_references` | All of the maths |
| `models.py:CompareRequest`, `ExchangeRate` | Request shape |
| `api.py:market_compare` | Route |

## Data it reads and writes
Reads `qualification_prices`, but only the rows of the requested packaging type (and rows with no type) via `workflow.load_prices`. A price of another packaging type could never match, so it is no longer loaded and no longer listed under `excluded`. Matched results are unchanged. Writes nothing from the route. Inside a market job the result goes into the job report.

## Rules, guards and edge cases
- Exact decimal numbers are used (no floating point).
- Exchange rates must have a source URL and a past date. The code does not check how old they are.
- A missing specification on either side blocks the match. This makes results strict.
- The route does not store who ran the comparison.

## Tests
`test_qualification.py`, `test_perf_qualification.py` (same results as the old load-everything code).

## Change notes
- 2026-12-01: Prices are filtered by packaging type in SQL before comparing (see Data section).
- 2026-11-25: First version of this document.
