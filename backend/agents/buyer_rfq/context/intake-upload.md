# Buyer RFQ — Intake and upload

> Last verified against code: 2026-12-01

## Purpose
Create one durable record for each buyer RFQ and store the buyer's original file safely.

## How it works, step by step
1. An admin calls `POST /rfqs` with a source id (and optionally company, email, message), or with an `enquiry_id`. With an enquiry id the row is read from `enquiries` and used as the source. After the record is made, `storage.auto_extract_enquiry` runs the same extraction as a manual upload on each file in the enquiry's attachment list (files under `data/files/enquiries/`; paths that escape that folder, missing files and files over 10 MB are skipped and logged as `rfq.auto_extraction_skipped`). The RFQ then sits in Needs Review. It does nothing if the RFQ already has an extraction.
2. `storage.intake_enquiry` tries `INSERT OR IGNORE` on `buyer_rfqs` (the `source_id` is unique), then reads the row back by `source_id`. If the row already existed it is returned and no event is logged, so the call is safe to repeat even when two requests arrive together. A new row gets an id like `RFQ-<16 hex>`, is stored with status "Received" and extraction status "Not Started", and logs `rfq.received`.
3. `intake_enquiry` does not read requirements, work out intent, match stock, or contact the buyer.
4. The admin calls `POST /rfqs/{id}/upload` with a file. The route reads at most 10 MB plus 1 byte, then `validate_attachment` checks size and file type.
5. It checks the MIME type fits the file type (csv, xlsx or pdf). A SHA-256 hash of the file is made.
6. Inside one transaction: if this hash was already extracted for the RFQ, return the existing detail. Otherwise move the RFQ to "Extracting".
7. The file is saved to `files/rfqs/<hash>.<ext>` if not already there. File names are cleaned.
8. `extract_and_persist` reads the file (see extraction file). On any error the RFQ extraction status becomes Failed and the user sees "Parsing failed; original retained for review".
9. At the end, if the state is still "Extracting", it moves to "Needs Review".

## Key code
| Where | What |
|---|---|
| `api.py:create` | Create an RFQ |
| `api.py:upload` | Upload and extract |
| `api.py:source` | Download the original file (checks hash format and suffix) |
| `storage.py:intake_enquiry` | Idempotent record creation |
| `storage.py:auto_extract_enquiry` | Extracts an enquiry's stored attachments right after creation |
| `storage.py:extract_and_persist` | Extract and save |
| `extraction.py:validate_attachment`, `attachment_hash` | File check and hash |

## Data it reads and writes
Reads `enquiries`. Writes `buyer_rfqs`, `buyer_rfq_events`, `buyer_rfq_extractions`, `buyer_rfq_workflow`, and files under `files/rfqs/`. All writes here are done by an admin or by the email workspace; none are reviewed before saving, but extraction output always needs review.

## Rules, guards and edge cases
- Writes need the admin role. Reads need only a valid session.
- Only CSV, XLSX and PDF are accepted by the route. 10 MB limit.
- Same file hash twice for one RFQ returns the existing result.
- The original is kept even if parsing fails.
- Email-based RFQs are created by `supplier_stock_monitor/email_workspace.py`, which calls `intake_enquiry` and `extract_and_persist` directly.

## Tests
`test_buyer_rfq_intake.py` (enquiry intaked once, source kept). `test_rfq_review.py` covers intake idempotency, permissions and source validation.

## Change notes
- 2026-11-25: Initial write-up from code.
