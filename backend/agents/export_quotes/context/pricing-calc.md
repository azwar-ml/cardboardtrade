# Export Quotes — Price calculation

> Last verified against code: 2026-12-02

## Purpose
`pricing.py` holds the maths that turns a shipment, a freight rate and a supplier price into costs and a selling price.

## How it works, step by step
**Freight (`freight_amounts`)**
1. Work out the volume in cubic metres: length x width x height (cm) x cartons / 1,000,000.
2. Pick the billable units from the basis: cubic metres, the larger of cubic metres and tons (`weight_measure`), number of containers, actual kg, chargeable kg, tons, or 1 for a flat route price.
3. For `chargeable_kg`, the units are the larger of gross kg and volume / divisor.
4. Billable units = the larger of that number and the quote's minimum billable units.
5. Base = billable units x rate. Total = base + all extra charges.
6. The seller part = base (if the seller pays freight) + charges the seller pays. The buyer part is the rest.
7. It also gives cost per kg, per ton, per cubic metre and per container.

**Sales (`calculate`)**
1. The quantity must be at least the supplier's MOQ.
2. Charge keys must be unique. A charge already inside the supplier or freight quote is refused, and so is any extra charge in the freight category.
3. Product cost = unit price x quantity, converted to the quote currency if needed. Mixed currencies need an exchange rate (USD to PKR).
4. Total seller cost = product + seller's share of freight + extra seller charges. Each amount is rounded to 2 decimals. An extra charge may have its own `currency` (USD or PKR). It is converted into the draft currency with the draft's exchange rate. With no currency it is taken as the draft currency. A different currency with no exchange rate is refused. A charge inside a freight quote must use that quote's currency.
5. Selling price: with `gross_margin`, cost / (1 - margin). With `markup`, cost x (1 + margin). It is rounded up to 2 decimals.
6. Gross profit = selling price - cost. Price per unit has 6 decimals.

## Key code
| Where | What |
|---|---|
| `pricing.py:freight_amounts` | Freight maths |
| `pricing.py:calculate` | Sales maths |
| `pricing.py:check_payer` | Which side pays each cost type under each trade term |
| `pricing.py:rounded` | Rounding (half up, or up for the selling price) |

## Data it reads and writes
Nothing. These are pure calculations. `api.py` saves the results.

## Rules, guards and edge cases
- All money uses exact decimals (80 digits of working precision), not floats.
- Trade-term rules in `check_payer`: export clearance is the buyer's under EXW, otherwise the seller's. Import clearance and duties are the seller's only under DDP. Freight is the buyer's under EXW, FCA and FOB, otherwise the seller's. Insurance is the seller's under CIF and CIP. Other categories are not checked.
- Margin must be 7 to 12 percent (D-009), with 2 decimals. The check is in `api.py` against `core/profit_policy.py`. The method must be gross margin (a `markup` draft gets a 422). The selling price is cost / (1 - margin), and cost includes every door-to-door cost (D-009, D-010).
- This is separate from `agents/operations/pricing.py`. The two do not share code.

## Tests
`test_freight_bases` (several cases), `test_margin`, `test_fx_markup_and_incoterm`.

## Change notes
- 2026-11-25: First write-up.

- 2026-12-01: `SalesDraft.method` is now optional (empty means the owner method, else gross margin). `margin` is any value above 0 and below 100 in the model; the 7-12 band (or the owner band) is checked in `api.py`. Math is unchanged.
- 2026-12-02: Owner decisions D-009 and D-010. The band is fixed at 7-12 percent. Gross margin is the only method. Math is unchanged.