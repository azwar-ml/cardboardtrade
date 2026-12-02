# Uploads, template, catalog and inventory

> Last verified against code: 2026-11-29

## Purpose
Vendors send stock lists. Staff store the raw file and a version in the Cardboard Package Excel template. The system checks each row. Checked rows become stock lots (`items`) that staff can view and match to buyers.

## How it works, step by step
1. Staff download the blank template from `/api/console/template` (built by `templateWorkbook` in `template.ts`, sheet `BULK_UPLOAD`). `COLUMNS` in `template.ts` lists every column, its type, allowed values and help text.
2. On `/console/uploads/new`, staff choose a vendor and attach the raw file(s) and the transformed template file. `storeFile` in `uploads.ts` saves each file under `data/files/<year-month>/<sha12>-<name>` and records its SHA-256.
3. `createUpload` inserts an `uploads` row and runs `runCheck` at once.
4. `runCheck` reads the template file (`readTabular`) and checks the rows (`checkRows`). Errors per row go in `issues`. Status becomes `checked` if at least one row is good, else `failed`. The parsed rows are saved in the `parsed` column. The example row in the template is ignored.
5. Status flow: uploaded, checked or failed, published, superseded. Staff can re-run the check from `/console/uploads/[id]`.
6. Publishing: in this folder, `publishDemoUpload` is the only code that turns checked rows into `items`. It accepts only the seeded demo uploads (it checks a fixed note text). How real vendor uploads are published is unclear; it may happen in the backend.
7. `queryInventory` in `inventory.ts` lists online `items` with filters (text, vendor, family, line, choice, ply, flute, material, location, minimum quantity, status). Default status is `online`.
8. `queryCatalogInventory` in `catalog-inventory.ts` lists catalog offers from the table `catalog_products` (filled by the Supplier Catalog Intake agent). It returns nothing if the table does not exist. Pages of 30.
9. `inventory-freshness.ts` reads the view `stock_inventory_freshness` (filled by the Supplier Stock Monitor agent). `stockRequiresConfirmation(id)` is true when stock is not "Fresh", not "Confirmed", has no price confirmation date, or the price confirmation is older than the allowed days. Matching skips those items. An item with no monitor record is also treated as "needs confirmation" (`stockRequiresConfirmation` returns true), so it is not matched.
10. `listingItems` in `match.ts` is stricter still. An item is only offered if it is `online`, has quantity, has a real price (not the demo model) and has not expired, and its vendor is `active`. It also needs a `stock_watch` row, an approved stock proposal, a stock policy that is enabled, and a real incoming vendor message (`direction = incoming`, not simulated, not quarantined). Demo uploads are never offered. If the freshness view does not exist, nothing is offered.

## Key code
| Where | What |
|---|---|
| `template.ts:COLUMNS`, `templateWorkbook`, `readTabular`, `checkRows` | Template format and row checks |
| `uploads.ts:storeFile`, `createUpload`, `runCheck`, `publishDemoUpload` | Store, check, publish demo |
| `catalog.ts` | Product lines (14, in four families), styles, choices, ports, origins, ply thickness, demo price model |
| `inventory.ts:queryInventory` | Stock lot search |
| `catalog-inventory.ts:queryCatalogInventory` | Catalog offer search |
| `inventory-freshness.ts` | Freshness lookup and guard |

## Data it reads and writes
Writes `uploads`, `items` (demo only), and files in `data/files/`. Reads `items`, `vendors`, `catalog_products`, `stock_watch`, view `stock_inventory_freshness`.

## Rules, guards and edge cases
- Stock from a blocked vendor cannot be published.
- 2nd choice rows need defect notes (per the template help text).
- A file with no "Supplier SKU" header fails with a clear message.
- Stored file names are cleaned and cut to 120 characters. Download routes block path escape and symlinks.
- Item references look like `CPI-<yymmdd>-<6 hex>`.
- Demo stock uses model prices, not vendor quotes (`price_source = demo-model`).

## Tests
No unit tests found. Playwright scripts such as `regression-browser.mjs`, `catalog-browser.mjs`, `stock-browser.mjs` look related. They were not run.

## Change notes
- 2026-11-29: Fixed step 9 (no monitor record now means "needs confirmation") and added step 10 (the full `listingItems` rules). The Supplier template download is now admin only (the sidebar link is hidden for sales users).
- 2026-11-25: First write-up.
