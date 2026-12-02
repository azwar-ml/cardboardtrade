# Supplier Stock Monitor — Attachments

> Last verified against code: 2026-11-29

## Purpose
Suppliers often reply with a CSV, Excel or PDF stock list. This part checks, stores and tracks those files so the reply reader can use them. (Attachments on free-form drafts are a different thing; see drafts.md.)

## How it works, step by step
1. A file arrives in one of two ways: an Admin uploads it (POST `/messages/{id}/attachments`), or the module fetches it from Resend (`attachments.retrieve`, called automatically after an inbound webhook, from the reconcile route, or by POST `/messages/{id}/attachments/retrieve`).
2. `prepare` cleans the file name, then `check_file` (from `supplier_catalog_intake/parsers.py`) decides the file kind (CSV, XLSX or PDF) and rejects bad content.
3. The file is saved under its SHA-256 hash name in `stock-attachments/` (same content means same file, stored once).
4. The malware scan runs (see below).
5. `store` adds a row in `stock_attachments` with status "Stored". Duplicates (same hash on the same message) are ignored. The maximum is 4 attachments per reply.
6. Later, `workflow.capture` parses each stored file. Status becomes "Parsed" or "Failed" (with "manual review required").

## Malware scan
- `prepare` looks for `clamscan` on the machine.
- If found, it scans the saved file. Exit code 1 means a virus: reject. Any other non-zero code or a timeout (20 seconds) means reject. A pass sets `scan_status` to "Clean".
- If `clamscan` is **not** installed: the file is accepted and `scan_status` is "Unavailable: scanner not installed", **unless** `STOCK_REQUIRE_MALWARE_SCAN` is `true`, in which case it is rejected.
- On rejection, a newly written file is deleted and no attachment row is kept.
- On this development machine the default is "no scanner, accept". Whether production has a scanner: unclear.

## Retrieving from Resend (`mail.ResendInbound.attachments`)
- Only works for real Resend messages, not simulated ones.
- Only `.csv`, `.xlsx`, `.pdf` are accepted. Inline images are skipped. Any other attachment type stops the retrieval with an error.
- At most 20 listed and 4 supported. The file size must match what Resend reported, and stay under the limit (`attachment_mb`, default 10, maximum 20).
- The download link must be HTTPS on `inbound-cdn.resend.com`. Redirects are not followed and the API key is never sent to the download host.
- If anything fails, the reply is kept but processing is blocked. The message `error` starts with "Attachment retrieval:" and the Admin must retry. Partial sets are never queued.
- Because Resend links expire, an expired link needs a fresh retrieve.

## Key code
| Where | What |
|---|---|
| `attachments.py:prepare` | Checks the file and runs the scan |
| `attachments.py:store` | Saves the database row and audit entry |
| `attachments.py:retrieve` | Fetches and stores files from Resend |
| `api.py:attachment`, `retrieve_attachments`, `download_attachment`, `retention` | Routes |
| `workflow.py:capture` | Parses stored files |

## Data it reads and writes
Writes `stock_attachments`, `stock_messages.error`, `stock_jobs.stage`, `stock_audit`, and files in `stock-attachments/`. Uploads and retrieval need an Admin or an inbound webhook that already passed the signature and sender checks.

## Rules, guards and edge cases
- Files can only be added before processing starts (job status Received or Failed), and never to a quarantined message.
- Download sends `application/octet-stream` and `nosniff`.
- Retention (POST `/retention`): deletes files older than `retention_days` (default 365) unless the message is still being processed or has a pending proposal. The row stays with status "Deleted", so the hash and audit remain; download then returns 410.
- Upload size limit is the setting (default 10 MB). The overall request limit is 21 MB.

## Tests
`test_stock_monitor.py` (`test_malware_scanner_rejects_and_retains_no_attachment_record`) and `test_resend_integration.py` (bad download metadata, retry, partial downloads, document formats). The "scanner required but missing" setting: unclear whether tested.

## Change notes
- 2026-11-25: First written from the code.
