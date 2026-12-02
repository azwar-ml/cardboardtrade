# Supplier Catalog Intake — Upload and limits

> Last verified against code: 2026-11-29

## Purpose
This part accepts a catalog from an admin and queues it for processing. It also stops oversized or abusive requests before the server reads them.

## How it works, step by step
1. The admin calls `POST /api/v1/catalog/imports` with one file, a `vendor_id`, and optionally `use_ai=true`. Or the admin calls `POST /api/v1/catalog/url` with a public web address.
2. `CatalogBodyLimit` (in `limits.py`) runs first, for every non-GET request under `/api/v1/catalog/`. It reads the body in pieces and stops with HTTP 413 if it grows too big. This also covers uploads sent in chunks.
3. For file uploads, `api.py:upload` reads the form (one file, at most two fields), checks the size again against `catalog_controls.max_file_mb`, cleans the file name (keeps only the base name, 150 characters), and calls `parsers.check_file`.
4. For URL imports, `resolve_public` from supplier discovery must accept the address. Otherwise the answer is 422.
5. `api.py:create` makes a SHA-256 fingerprint of the file (or of the URL). In one database transaction it checks the supplier exists and is not blocked, looks for a duplicate job, checks the queue is not full, saves the file, copies the supplier's saved column mapping into the job, and writes the job row and an audit entry.
6. The result is `{id, duplicate}`. The worker picks the job up later.

## Key code
| Where | What |
|---|---|
| `limits.py:CatalogBodyLimit` | Size cap for the whole request body |
| `api.py:upload` | File upload route |
| `api.py:url_import` | Website import route |
| `api.py:create` | Fingerprint, duplicate check, queue limit, store file, insert job |
| `api.py:controls` | Sets pause, max rows, max file size |

## Data it reads and writes
Writes `catalog_jobs` and `catalog_audit`, and saves the file under `catalog-sources/<fingerprint>.<kind>`. Reads `vendors`, `catalog_mappings`, `catalog_controls`. These writes are automatic. Nothing is published at this stage.

## Rules, guards and edge cases
- Body cap is 256 KB for all catalog routes, except `/imports`, where it is `max_file_mb` plus 128 KB.
- Default `max_file_mb` is 10. The controls route allows 1 to 20. `max_rows` defaults to 2000 and may be 1 to 10000.
- Only one file per upload (422 otherwise).
- A blocked supplier cannot import (409).
- The same file for the same supplier returns the old job with `duplicate: true`. For URLs, the fingerprint is the URL, unless `reviewed_refresh` is true. Then a random part is added so it counts as a new look at the page.
- If 20 or more jobs are Queued or Processing, the new import gets 429.
- Un-pausing the controls goes through the operations approval check (`enforce_configuration`). Pausing does not.
- Every route needs an admin.
- The upload form is read with a 2048-byte part limit (`max_part_size=2048`). How that interacts with the file part itself is unclear.

## Tests
`test_catalog_intake.py` covers: one-file and bounded bodies, duplicate import, file limits, SSRF/local URL rejection, explicit website re-observation, and authorization of all sensitive routes. Chunked-upload behaviour is only covered indirectly (unclear).

## Change notes
- 2026-11-25: First version of this document.
