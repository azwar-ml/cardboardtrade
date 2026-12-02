# Pricing and freight

> Last verified against code: 2026-12-02

## Purpose
This turns a vendor's price into an offer price for a buyer. It adds inland freight, port charges, ocean freight and our margin. Admins edit the settings on the pricing page.

## How it works, step by step
1. Settings come from the `settings` table through `pricingSettings()`. Keys: `fx_pkr_per_usd` (default 280), `margin_pct` (12), `fob_usd_per_cbm` (9), `min_margin_usd_per_pc` (0.005). Bad values fall back to those defaults.
2. `volumeOf` estimates the shipping volume (CBM) and weight of 1,000 pieces. It uses the vendor's bundle size if given. Otherwise it estimates from the flat size, ply thickness and a 1.18 packing factor. `flatArea` handles bags, beverage boxes, pizza and laptop boxes, and normal cartons.
3. `quote(item, portCode, settings)` works out:
   - EXW in USD: the USD price, or the PKR price divided by FX.
   - FOB Karachi: EXW plus volume per piece times (inland rate for the item's city plus the FOB charge per CBM).
   - CFR: FOB plus the volume share of a 40ft HC freight rate for the buyer's port (68 CBM usable, `CBM_PER_40HC`).
   - Offer price: cost / (1 - margin) (gross margin, D-009), but at least cost plus the minimum per piece, and never above the 12% ceiling.
4. `pcsPer40` says how many pieces fit in one 40ft HC.
5. On the page `/console/admin/pricing` (admin only), a server action collects the form values. It calls `saveLegacy("pricing", ...)` or `saveLegacy("freight", ...)` in `legacy-actions.ts`.
6. `saveLegacy` posts to the backend at `/api/v1/operations/legacy/<resource>` with the session cookie, a version hash of the current values, and a database id header. It refuses if the backend answers with a different database id. The backend's Policy & Data Guard may block a change and return a review case number.

## Key code
| Where | What |
|---|---|
| `pricing.ts:pricingSettings`, `lanes`, `lane`, `inlandRate` | Read settings and rates |
| `pricing.ts:volumeOf`, `flatArea` | Volume and weight estimate |
| `pricing.ts:quote` | EXW to FOB to CFR to offer |
| `legacy-actions.ts:saveLegacy`, `recordVersion` | Save through the backend with a version check |
| `catalog.ts:PORTS`, `ORIGINS`, `CBM_PER_40HC` | Default ports, rates and inland costs. Marked "CONFIRM with forwarder". |
| `app/console/(app)/admin/pricing/page.tsx` | The admin page |

## Data it reads and writes
Reads `settings`, `freight_lanes`, `origins`, `items`. The page writes through the backend, not directly. Saves can be blocked or reviewed by the backend guard.

## Rules, guards and edge cases
- A bad or missing FX setting uses the fallback 280. `pricingSettings().fx` says so, and screens show a warning banner (`PricingNotes`). The inventory export has an "FX status" column.
- A buyer with no known port gets no CFR price, only FOB.
- Default freight and inland rates in `catalog.ts` are placeholders to confirm with a forwarder.
- The pricing page text says "legacy pricing defaults". Why it is called legacy is unclear.
- The internal inventory export (`/api/console/inventory/export`) shows cost build-up and must not go to buyers.

## Tests
`scripts/pricing-math.test.mjs` tests the pure maths (markup, gross margin, unset policy, band, FX status). The backend has its own tests for the legacy save route; they were not checked here.

## Change notes
- 2026-11-25: First write-up.

## Owner policy settings (2026-12-01)
- Decided 2026-12-02 (D-009): gross margin only, with the band fixed at 7-12%. `pricing-math.ts` `profitPolicyState` always returns that policy. The old `profit_method`, `profit_band_min` and `profit_band_max` rows in `settings` are ignored. `settingsConflict` is true if they disagree, so the page can warn. The owner policy is shown read-only (`ProfitPolicyForm`, no save).
- Gross margin is cost / (1-m). `bandedMargin` keeps the saved margin inside 7-12. `applyProfit` never prices above cost / 0.88 (the 12% ceiling), even when the minimum per piece would push it higher.
- CFR prices use unconfirmed freight lanes. They are labelled "CFR (estimate - freight not confirmed)" on the inventory page and export, sendout pages, buyer emails and Excel lists (OQ-048). They are indicative only. `CFR_ESTIMATE_NOTE` says they exclude destination customs and delivery. Binding door-to-door quotes come from Export Quotes (D-010).
- Carton volume (`volumeOf`) is unchanged and flagged with a code comment and a footnote (OQ-051).