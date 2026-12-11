# Export Quotes — Sales records

> Last verified against code: 2026-12-02

## Delivery and pilot authorization

The current reviewed requirement supplies the delivery point and country through the approved shortlist. Both the draft save and final approval require the selected freight record to match. Country aliases and ordinary spacing are allowed. A port may differ from the buyer's final delivery point.

Super Admin can designate a valid replacement only after rejecting the first draft and before any quote in the pilot has been approved. Both draft histories record the switch. An older approved quote with a mismatched delivery point still retains its audit history and is shown as blocked.

## Purpose
A sales record is a priced quote for a buyer. It is built from an approved supplier shortlist (from Buyer Matching), a verified freight quote and a supplier price. It is for internal review only. Nothing is sent to the buyer.

## How it works, step by step
1. An admin sends `POST /api/v1/export-quotes/sales` with the shortlist id, the freight quote id, the supplier's quotation, the currency, the margin, and optional exchange rate and extra charges.
2. The route starts a write transaction and loads the freight quote and its provider.
3. `valid_shortlist()` checks the shortlist (see rules). It returns the shortlist version.
4. `pricing.py:calculate` works out the amounts. A maths problem gives a 422.
5. The record is saved as kind `sales` with the draft, the shortlist version, the amounts and a copy of the freight quote.
6. Each time it is read, `sales_blockers()` runs again and the reply lists `blockers` and `pricing_approved`.
7. `POST /records/sales/{id}/review` with `approve` first calls `enforce_action(... 'commercial_outbound' ...)` from Operations, then re-checks the blockers. Any blocker gives a 409.

## Key code
| Where | What |
|---|---|
| `api.py:valid_shortlist` | Checks the shortlist is approved, current, complete, in pieces, with the same quantity and a single supplier |
| `api.py:sales_blockers` | Builds the list of reasons the quote cannot be approved |
| `api.py:add_sales` | The route |
| `api.py:review` | Approval |

## Data it reads and writes
Writes `export_records` (kind `sales`) and `export_audit`. Reads `buyer_match_shortlists`, the match candidates, the freight and provider records, and the Operations policies (`compliance` and `pricing`).

## Rules, guards and edge cases
Blockers that can appear:
- Missing costs listed by the admin.
- The Operations compliance policy does not set `quote_authorization` to Allow.
- There is no Operations pricing policy, the gross margin is below its minimum margin, or the Operations minimum is outside 7-12.
- The freight quote is not "Verified current" (shown as `QUOTE_REQUIRED`).
- The shipment date has passed, the supplier quotation has expired, or the exchange rate has expired.
- The freight quote expires before the shipment date (it can still be valid today).
- Incoterm cost lines are missing. CIF and CIP need at least one charge with category `insurance`. DDP needs at least one charge with category `duties_taxes`. The line can be in the freight quote charges or in the sales draft additional charges. The categories are a fixed list, so no keyword matching is needed. Creating the draft is still allowed without these lines. Only approval is blocked.
- Door-to-door (D-010, `door_to_door_blockers`): the term must be DAP, DPU or DDP. The verified freight quote must have a seller-paid `delivery` charge. DDP also needs `import_clearance` and `duties_taxes` on that verified quote. A line typed only into the sales draft does not count, and the blocker says so.
- The shortlist changed since the quote was built, or is no longer approved, current and complete.
- The destination country is outside the target markets (Gulf, UK, USA, EU; D-008) or unknown ("Destination: ..."). The same check stops `POST /sales` with a 422.

Other rules:
- The shipment quantity must equal the shortlist quantity, and the unit must be pieces (`pcs`).
- The shortlist must point to one supplier, and the supplier name in the quote must match it (ignoring case).
- D-022 requires the approved delivery point and country for freight delivery and the Incoterm named place on DAP, DPU and DDP. The freight product and typed supplier price and currency must match every approved allocation. The price is checked as a verified supplier cost per piece in its original currency. Staff verify the original written quote and review revised inventory evidence before making a new shortlist for a change in price.
- Margin must be between 7 and 12 percent (D-009). The Operations minimum margin can raise the floor inside 7-12. An Operations minimum outside 7-12 is a blocker until an admin publishes a corrected policy (`effective_minimum`).
- `pricing_approved` is true only if the status is "Approved" and there are no blockers now. So an approved quote can stop being usable later, for example when it expires.
- On approval, the record payload gets an `approval` entry with `pricing_policy_id` and `minimum_margin` (the Operations values that were checked). The audit reason repeats them. Nothing else in the payload changes.
- The shipment date comes from the freight quote's shipment. We did not find a separate buyer delivery date on the shortlist that we could use, so only this date is checked.
- If Operations sets `commercial_outbound` to Block or Needs Review, approval is refused with a 409 and the attempt is logged.

## Tests
`test_sales_approval_requires_current_verified_freight` covers approval. `test_authorization_and_country_filters` has a name that points to buyer discovery, so how much it covers sales is unclear.

## Change notes
- 2026-11-25: First write-up.
