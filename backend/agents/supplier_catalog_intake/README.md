# Supplier Catalog Intake

> Lets an admin import a supplier's product list (a file or a web page), check every row by hand, and publish approved rows as catalog products.
> Last verified against code: 2026-11-29

## What it does
An admin picks a supplier and uploads a catalog file (XLSX, CSV, PDF, DOCX or TXT) or gives a public web page address. A background worker reads the file and turns each product row into a clean, standard record. The admin then reviews each row, fixes mistakes, approves or rejects it, and publishes the approved rows. Nothing is published without an admin decision. Catalog products are "supplier claims". They are not confirmed ready stock.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes: upload, URL import, review, edit, publish, export |
| `limits.py` | `CatalogBodyLimit`, a guard that caps request size before the upload is read |
| `parsers.py` | Safe readers for XLSX, CSV, PDF, DOCX, TXT and HTML tables |
| `normalization.py` | Product model, column-name aliases, number/unit cleanup, checks, product "identity" hash |
| `ai.py` | Optional Gemini reading of files that have no table (one request per job) |
| `workflow.py` | Background job steps (parse, then validate), duplicate checks, publish, restart recovery, worker loop |
| `storage.py` | Database helpers, audit log, job status refresh, demo-input switch |
| `schema.sql` | Table definitions |

## API routes
Prefix: `/api/v1/catalog`. Guard: `admin` (every route).
| Method + path | Purpose |
|---|---|
| GET `/summary` | Dashboard counts, recent jobs, controls, AI status and usage |
| GET `/options` | Supplier list, product categories, product fields |
| POST `/imports` | Upload one catalog file |
| POST `/url` | Import from a public web page |
| GET `/imports`, GET `/imports/{job_id}` | List jobs, job detail |
| GET `/imports/{job_id}/source` | Download the original uploaded file |
| POST `/imports/{job_id}/action` | Cancel, retry or remap columns |
| POST `/controls` | Pause the worker, set max rows and max file size |
| GET `/rows` | Search extracted rows |
| POST `/rows/{row_id}/edit` | Admin correction of one row |
| POST `/imports/{job_id}/review` | Approve, reject, request correction, or publish |
| GET `/products` | Published catalog products |
| GET `/export` | CSV export of published products |

## Background work
A worker loop (`workflow.worker`) checks every second for the oldest queued job and runs it. It stays idle while the controls are paused. `backend/main.py` starts it at startup. Before that, `recover_catalog()` puts any job stuck in "Processing" back in the queue. See [context/worker-recovery.md](context/worker-recovery.md).

## Data it owns
Created by `schema.sql` (run by `storage.migrate()` at startup): `catalog_jobs`, `catalog_rows`, `catalog_products`, `catalog_audit`, `catalog_mappings`, `catalog_controls`, `catalog_ai_cache`, `catalog_ai_usage`. Uploaded files are saved in a `catalog-sources` folder next to the database file.

It **reads** from other modules: `vendors`, `users`, `items` (to warn about matching ready-stock lots), `qualification_jobs` and `discovery_leads` (only to show verification status), and the product category list in `frontend/lib/trade/catalog.ts`.

## Settings (env vars)
| Name | What it controls |
|---|---|
| `CATALOG_ALLOW_DEMO_INPUT` | Allows demo rows, but only if the database folder name starts with `.qa-` |
| `CATALOG_GEMINI_KEY_NAME` | Which Gemini key slot the catalog AI may use (not in `.env.example`) |
| `CATALOG_GEMINI_FREE_TIER_CONFIRMED` | Must be `true` to turn catalog AI on (not in `.env.example`) |
| `GEMINI_API_KEY_*`, `GEMINI_MODEL`, `GEMINI_API_VERSION`, `GEMINI_QUOTA_REVIEWED_AT` | Shared Gemini settings, see the supplier qualification module |

## Connections
- **Uses:** `supplier_discovery` (admin guard, database connection, safe URL checks, page fetching), `supplier_qualification/gemini.py` (shared AI layer), `operations` (approval gate for publishing and for un-pausing).
- **Used by:** the frontend inventory pages read `catalog_products`. `SupplierPublicEvidence.tsx` also shows links to catalog rows.

## Console UI
- `frontend/components/console/SupplierCatalogIntake.tsx` (admin screen; calls `/api/console/catalog/*`)
- `frontend/components/console/CatalogInventory.tsx` (shows published catalog inventory)

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_catalog_intake.py` | Full workflow, bad files, limits, duplicates, units, AI rules, publish rules, auth |
| `backend/catalog_qa.py` | Not a test. A manual helper that builds a throwaway QA database (folder must start with `.qa-`) |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_catalog_intake.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/upload-and-limits.md](context/upload-and-limits.md) | Upload routes and size limits |
| [context/file-parsing.md](context/file-parsing.md) | How each file type is read safely |
| [context/normalization-mapping.md](context/normalization-mapping.md) | Column mapping, units, checks, identity |
| [context/ai-mapping.md](context/ai-mapping.md) | Optional Gemini reading, cache and budget |
| [context/row-review-publish.md](context/row-review-publish.md) | Review, duplicates, publish |
| [context/worker-recovery.md](context/worker-recovery.md) | Worker loop and restart recovery |

## Known gaps

Related open questions: OQ-009, OQ-017 (#8), OQ-019, OQ-021, OQ-024, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The two catalog AI settings (`CATALOG_GEMINI_KEY_NAME`, `CATALOG_GEMINI_FREE_TIER_CONFIRMED`) are not listed in `backend/.env.example`, so an operator will not find them there.
- The AI code allows key slots 1, 2 and 4 to 15 but not 3. The `.env.example` comment says keys 4 to 15 are unused. So catalog AI needs an explicit key assignment that is not documented anywhere obvious.
- A PDF or DOCX that is mostly prose gets no rows unless optional AI is on and set up.
- The catalog AI cache never expires.

## Hardening notes (2026-11-29)
- `validate_node` loads the vendor's catalog products once (`workflow.vendor_products`) before taking the write lock, and passes them to `duplicates(..., products=...)` for every row. Results are the same as before.
- New index `catalog_jobs(status)` in `schema.sql`.
- Tests: `tests/test_hardening_batch_b.py`.

## Supplier portal files

Supplier portal catalogs can be replaced while retaining earlier stored evidence. The portal queues the current revision; Catalog Intake checks the source hash again before publishing, so an older portal file that the supplier replaced cannot be used for a new internal publication. Published products retain their provenance. Buyer visibility is a separate Trade Ops decision on verified stock.
