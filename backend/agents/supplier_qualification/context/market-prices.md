# Supplier Qualification — Market prices

> Last verified against code: 2026-12-01

## Purpose
Collect market price references for packaging products, each with proof from a real page. These are the inputs to price comparison.

## How it works, step by step
1. A market job (`POST /market/research`) takes a search text (3 to 300 characters) and optionally a comparison request. It runs the same collect and evaluate steps as a supplier job.
2. For each fetched page, `research.structured_prices` reads JSON-LD `Product` data. It keeps a price only if: the product states a channel (wholesale or retail), the offer has a unit quantity (unit code `C62`), and the visible page text contains the amount and currency. Specification fields come from the product's extra properties.
3. `research.extract_prices` saves those to `qualification_prices`. Rule-based only.
4. `research.price_observations` also records price ranges found in text, but marks them "Excluded until the exact variant, unit, material... are established".
5. Gemini (market workload) may suggest provisional prices. These are only shown in the report. They are not saved as references.
6. An admin can save a reference by hand with `POST /market/prices`. The reference must match a retrieved page in the named job: same evidence id, same URL, exact quote, same observation date, and not from a search snippet or a form submission. `validate_price_quote` checks that the amount, currency, unit quantity, each specification field and each cost appear in the quote.

## Key code
| Where | What |
|---|---|
| `research.py:structured_prices` | JSON-LD price reading |
| `research.py:extract_prices`, `price_observations` | Saving and noting prices |
| `research.py:validate_price_quote` | Proof check for a price |
| `api.py:add_price`, `prices` | Save and list references |
| `models.py:PriceReference` | The data shape and its rules |

## Data it reads and writes
Reads `qualification_evidence`. Writes `qualification_prices` (unique by a hash of the content, so repeats are ignored). Rule-extracted prices are saved automatically. Manual ones are saved by an admin.

## Rules, guards and edge cases
- A price needs: positive amount, 3-letter currency, pieces per unit, channel, price kind (advertised, estimated or confirmed quotation), source URL without login details, a past date with time zone, and a quote.
- Shipping, tax and other costs are optional but must appear in the quote if given.
- AI-suggested prices never enter the price table on their own.
- Prices with a missing spec, unit or channel stay as notes only.

## Tests
`test_qualification.py`, `test_flat_gemini_schemas.py` (market output rules).

## Change notes
- 2026-12-01: `GET /market/prices` is paged (`limit` default 5000, max 20000, `offset`) and also returns `total`. The job price step (`workflow.evaluate`) loads only the price rows from its own evidence pages, and only same-type rows for a comparison, through `workflow.load_prices`.
- 2026-11-25: First version of this document.
