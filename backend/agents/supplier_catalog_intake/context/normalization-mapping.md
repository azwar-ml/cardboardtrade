# Supplier Catalog Intake — Normalization and column mapping

> Last verified against code: 2026-11-29

## Purpose
Different suppliers name their columns differently. This part matches column names to standard product fields, cleans the values, and checks them. It never invents prices, stock or sizes.

## How it works, step by step
1. `header_mapping` matches each column name to a field. It lowercases the name, strips punctuation, and looks it up in the `ALIASES` table (for example "Total GSM" maps to `gsm`). A custom mapping saved for the supplier wins over the built-in aliases.
2. `normalize` goes through each raw value. Formulas (starting with `=`) are rejected. Number fields become exact decimal strings. A column named like "Price PKR" also sets the currency. "Unit price" sets the price unit to "piece".
3. Length, width and height are converted to millimetres. The unit comes from the column name (mm, cm, in, m) or a `unit` column. Default is mm.
4. Text such as ply ("3-ply") and flute is tidied. The `line` (product category) is matched, ignoring case, to the category list.
5. Missing `observed_at` gets the job creation time. Missing `availability` becomes "Supplier reported stock" if a quantity exists, else "Catalog only".
6. `validate` checks the record with the `Product` model, then adds rules (see below).
7. `identity` builds a SHA-256 hash from key fields (SKU or name, line, sizes, board, ply, flute, gsm, grade, style, print, coating, colour, customization, choice). It is used to find duplicates.

## Key code
| Where | What |
|---|---|
| `normalization.py:ALIASES` | Column name table |
| `normalization.py:header_mapping` | Column to field matching |
| `normalization.py:normalize` | Cleaning and unit conversion |
| `normalization.py:validate` | Final errors and warnings |
| `normalization.py:identity` | Duplicate-detection hash |
| `normalization.py:taxonomy` | Reads the category list from `frontend/lib/trade/catalog.ts` |
| `api.py:job_action` (`remap`) | Saves a new column mapping |

## Data it reads and writes
Reads the category file on disk. Mapping is stored in `catalog_jobs.mapping` and, per supplier, in `catalog_mappings`. The remap action overwrites the supplier's saved mapping (a human action, logged in `catalog_audit`).

## Rules, guards and edge cases
- Errors (block approval): bad number, unknown unit, formula, unknown category, price without currency and price unit, missing or invalid `observed_at`, values outside allowed ranges. Currency may only be PKR or USD.
- Warnings (do not block): stock unknown, price unknown, dimensions incomplete.
- A remap may only use real product fields (or `unit`), at most 150 entries. It is refused if any row already has a review decision.
- Rows from a different known supplier are dropped. Rows whose supplier name matches nobody get an error. Columns starting with "buyer target" are blocked, because buyer benchmark prices are not supplier offers.
- Rows marked DEMO get an error unless demo input is allowed (see README settings).
- The category list is read from a frontend file. If that file moves, validation breaks (whether this is tested is unclear).

## Tests
`test_catalog_intake.py`: units and unknowns (parametrized), invalid values, mapping with missing headers, legacy buyer benchmark blocked, demo rows rejected outside QA, unknown source supplier.

## Change notes
- 2026-11-25: First version of this document.
