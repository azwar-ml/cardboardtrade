# Export Quotes — Freight quotes

> Last verified against code: 2026-11-25

## Purpose
A freight quote is one rate from one provider for one shipment. It must be verified by a human before a sales quote may use it.

## How it works, step by step
1. An admin sends `POST /api/v1/export-quotes/freight` with a provider id, the shipment, the pricing basis, the rate, the currency, where the rate came from, the dates and who pays the freight. Extra cost lines (charges) are optional.
2. The route checks the provider exists (404 if not). `pricing.py:FreightQuote` checks the rest.
3. The record is saved as kind `freight`, status "Pending review".
4. An admin calls `POST /records/freight/{id}/review` with `verify` or `reject`.
5. `verify` is refused (409) if the rate is expired, is only "estimated", or is rejected, or if the provider is not approved.
6. When read, `view()` adds the provider name, a `rate_status` and a cost comparison.

## Key code
| Where | What |
|---|---|
| `pricing.py:FreightQuote` | Shape and checks, including `validate_rate` |
| `pricing.py:check_payer` | Who must pay each cost type under each trade term |
| `pricing.py:freight_amounts` | Cost maths (see [pricing-calc.md](pricing-calc.md)) |
| `api.py:freight_status` | Works out the status shown to users |

## Data it reads and writes
Writes `export_records` (kind `freight`) and `export_audit`. Reads the provider record.

## Rules, guards and edge cases
- The basis must fit the mode. Sea LCL: `cbm`, `weight_measure`, `metric_ton`, `route`. Sea FCL: `container`, `route`. Air: `chargeable_kg`, `actual_kg`, `route`. Express: `chargeable_kg`, `route`. Inland: `route`.
- `chargeable_kg` needs the provider's volumetric divisor.
- The quote date cannot be in the future, and must not be after the "valid until" date.
- Base freight is the rate itself. A charge in category `freight` or with key `base_freight` is refused.
- Each charge key must be unique, in lower case with underscores.
- `rate_status` values: "Rejected", "Expired", "Verified current", "QUOTE_REQUIRED" (verified but provider not approved), or the source kind (for example "estimated", "published", "provider_quoted") when it is not yet verified.
- Source kinds: `estimated`, `published`, `provider_quoted`, `approved_integration`, `official_api`.
- Nothing fetches rates from a live provider. The admin types the source. `approved_integration` and `official_api` are labels only; no integration code exists in this module.

## Tests
`test_freight_bases`, `test_fx_markup_and_incoterm`, `test_freight_review_gates_and_audit`.

## Change notes
- 2026-11-25: First write-up.
