# Buyer RFQ — Extraction

> Last verified against code: 2026-12-01

## Purpose
Turn a buyer's file into a draft list of line items with evidence, using fixed rules. The draft is always marked "review required".

## How it works, step by step
1. `extraction.extract_attachment` calls `validate_attachment`, which uses `check_file` from `supplier_catalog_intake.parsers`.
2. `parsers.parse` reads the file with a row limit of 2000. That shared parser uses `openpyxl` (Excel), `pypdf` (PDF text) and `defusedxml` (safe XML for DOCX), plus the standard library for CSV. It also guards against zip bombs and bad signatures.
3. Each row becomes a line item (`_row_to_item`). It looks for columns named product, name, description or item; material or grade; gsm or basis weight; quantity or qty; unit; and a size column (Size, Dimensions, Dims or LxWxH). A size such as `400x300x300 mm` (x, × or * between the numbers) becomes `{raw: "400 x 300 x 300 mm", length, width, height, unit}`; a header like `Size (mm)` supplies the unit. If the text cannot be read, only `raw` is kept. Numbers are read from the first word of the cell, with commas removed.
4. Each item and each text block gets an `Evidence` record: file name, quote (up to 1000 characters), location (page, worksheet, row) and method `deterministic-parser`.
5. The draft lists `missing_fields`: `line_items` if nothing was found, and `quantity` if no item has a quantity.
6. `storage.extract_and_persist` saves the draft as an extraction with status "Review Required", the parser warnings, and an event.

## Key code
| Where | What |
|---|---|
| `extraction.py:extract_attachment` | Main entry |
| `extraction.py:_row_to_item` | Row to line item |
| `extraction.py:RFQExtractionDraft` | Draft shape |
| `storage.py:extract_and_persist` | Saves the draft (skips if same hash exists) |
| `supplier_catalog_intake/parsers.py` | `check_file`, `parse` |

## Data it reads and writes
Writes `buyer_rfq_extractions` (draft JSON, warnings) and `buyer_rfq_events`, and sets `buyer_rfqs.extraction_status`. Nothing is approved automatically.

## Rules, guards and edge cases
- Gemini is not used. The module comment says Gemini would be a separate, authorized adapter that is never called implicitly, and no such adapter exists in this folder. `settings` returns `gemini_enabled: false`. The prompts `rfq_extraction` and `rfq_amendment` in `buyer_foundation/prompts.py` are not used here.
- Unreadable numbers are left empty (not guessed).
- The unit is copied as typed. It is checked later at approval (see review file).
- Dimensions are kept as raw text only.
- Free text in the email body is not read by this module. Only the attached file is.

## Tests
`test_buyer_rfq_extraction.py`: CSV multi-line and duplicate hash, XLSX and invalid files, TXT and DOCX parsing, and persistence that keeps missing fields. There is no test for real PDFs here (unclear).

## Change notes
- 2026-11-25: Initial write-up from code.
