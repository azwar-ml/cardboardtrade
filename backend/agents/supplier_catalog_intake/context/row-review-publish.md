# Supplier Catalog Intake — Row review and publish

> Last verified against code: 2026-11-29

## Purpose
This is the human gate. Every extracted row must be checked, corrected if needed, approved, and then published. Published rows become catalog products.

## How it works, step by step
1. When the worker finishes parsing, rows are saved in `catalog_rows` with status "Needs Review" and the job moves to "Needs Review".
2. The admin looks at rows (`GET /rows`), each with its errors, warnings and possible duplicate matches.
3. To fix a row, the admin calls `POST /rows/{id}/edit` with the row `version`, new data and a reason (3 or more characters). The row is re-checked and goes back to "Needs Review". The old and new data are logged.
4. `POST /imports/{job}/review` with `approve`, `reject` or `correction` (up to 100 rows, with a note). Approval needs: no source blockers, no validation errors, no duplicate conflicts.
5. With `publish`, `workflow.publish` runs in one transaction. Every selected row must be "Approved". The operations approval gate (`enforce_action`, action `catalog_publication`) must pass.
6. For each row: re-validate, re-check duplicates and source blockers, then insert a new `catalog_products` row. Or, if the admin chose a `target_id`, update only the chosen `update_fields` of that existing product.
7. Rows become "Published". `refresh_status` sets the job to Partially Approved, Needs Review or Completed.

## Key code
| Where | What |
|---|---|
| `api.py:edit`, `api.py:review` | Edit and decision routes |
| `workflow.py:duplicates` | Finds same identity, same SKU, similar name (fuzzy score above 88), repeats in the same import, matching ready-stock lots |
| `workflow.py:source_blockers` | Blocks wrong-supplier rows and buyer benchmark data |
| `workflow.py:publish` | Publishing and reviewed updates |
| `storage.py:refresh_status` | Job status from row statuses |

## Data it reads and writes
Reads and writes `catalog_rows`, `catalog_products`, `catalog_audit`. Reads `items` (only to warn). Publishing does not change `items`, so catalog approval does not change ready stock. Every decision is a human action and is logged.

## Rules, guards and edge cases
- Edits use a version number. A stale version gets 409.
- A published row, or a row in a job that is Cancelled, Processing, Queued or Failed, cannot be edited.
- A blocked supplier cannot publish.
- A duplicate of an existing offer is an error unless the admin picks an explicit update target.
- An update is refused if the existing product is newer than the import, or has a later `observed_at`. The admin must pick exact fields to update.
- Demo evidence cannot be published outside a QA database.
- Publication conflicts (database unique rule) return 409 "refresh and review duplicates".
- `GET /export` writes up to 10,000 products as CSV. Cells starting with `=`, `+`, `-` or `@` get a leading quote to stop spreadsheet formula tricks.

## Tests
`test_catalog_intake.py`: complete workflow, duplicate and SKU variations, transactional bulk publication, reviewed updates change only selected fields, stale updates and optimistic edits, export formula escape, decision guards.

## Change notes
- 2026-11-25: First version of this document.

## Duplicate check speed (2026-11-29)
- `duplicates()` takes an optional `products` list. The import step preloads it once per job. The review and publish routes still read the table themselves, because they check one row at a time.
