# Export Quotes — Shipment requests

> Last verified against code: 2026-11-25

## Purpose
A request describes one shipment: where from, where to, what, how many cartons, the box size and weight, the transport mode and the trade term. The app uses it to find freight quotes that are already verified for exactly that shipment.

## How it works, step by step
1. An admin sends `POST /api/v1/export-quotes/requests` with the shipment details.
2. `pricing.py:Shipment` checks the data (see rules below).
3. `put()` saves it as kind `request`, status "Pending review".
4. When the record is read, `view()` looks through all freight quotes with status "Verified". A quote matches if its shipment is identical to this request and its current status is "Verified current".
5. The reply lists `verified_quote_ids`, best first, and sets `rate_status` to "Verified current" or "QUOTE_REQUIRED".

## Key code
| Where | What |
|---|---|
| `pricing.py:Shipment` | Shipment shape and checks. The `cbm` property gives cubic metres |
| `api.py:view` (kind `request`) | Finds matching verified quotes |
| `api.py:add_request` | The route |

## Data it reads and writes
Writes `export_records` (kind `request`). Reads `export_records` of kind `freight`.

## Rules, guards and edge cases
- Origin country is always Pakistan.
- Quantity and cartons must be above 0. Length, width, height and gross weight must be above 0. Net weight cannot be more than gross weight.
- The mode is one of `sea_lcl`, `sea_fcl`, `air`, `express`, `inland`. FCL needs a container type and a container count.
- The trade terms FOB, CFR and CIF need a sea mode.
- Ranking: official API first, then approved integration or published, then provider quoted. Newer records win ties.
- The only review action that works on a request is `reject`.
- Matching needs the whole shipment to be identical, including the shipment date. A small change means no match. This may be stricter than the team expects (unclear).

## Tests
No test clearly covers request matching. The freight-basis tests and `test_freight_review_gates_and_audit` cover the shipment rules.

## Change notes
- 2026-11-25: First write-up.
