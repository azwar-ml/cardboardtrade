# Supplier Catalog Intake — File parsing

> Last verified against code: 2026-11-29

## Purpose
Turn an uploaded file or web page into a list of raw product rows, without running anything inside the file and without guessing.

## How it works, step by step
1. `parsers.check_file` looks at the file extension and basic content. Allowed types: xlsx, csv, pdf, docx, txt.
2. The worker calls `parsers.parse(content, kind, limit, mapping)`. Web pages use `parsers.parse_html`.
3. Each type finds table rows and passes them to `table_rows`.
4. `table_rows` looks at the first 30 rows for a header row. A header counts only if at least two columns map to known product fields and one of them is name, description or line.
5. Each later row becomes `{raw: {header: value}, source: {worksheet/page/table, row, header_row, text}}`. This keeps the evidence of where the value came from.

## Key code
| Where | What |
|---|---|
| `parsers.py:check_file` | Signature and safety checks |
| `parsers.py:table_rows` | Header finding and row building |
| `parsers.py:parse` | One branch for each file type |
| `parsers.py:parse_html` | HTML tables (up to 30 per page) |

## Data it reads and writes
No database access. It only returns rows, warnings and page text. The caller (`workflow.py`) saves them.

## Rules, guards and edge cases
- **XLSX/DOCX** must start with `PK` and be a real zip. Rejected if: more than 1500 entries, expanded size over 60 MB, encrypted entries, a `vbaProject.bin` macro file, a very high compression ratio, or a missing `[Content_Types].xml` / `xl/workbook.xml` / `word/document.xml`.
- **XLSX**: opened read-only, formulas not calculated, hidden sheets skipped, at most 40 sheets, 150 columns, and about `limit + 35` rows per sheet.
- **CSV**: tries UTF-8 then cp1252. The separator (comma, semicolon, tab, pipe) is guessed. Max 150 columns.
- **TXT**: must be UTF-8 without NUL bytes. Rows are split on two or more spaces, tabs or `|`.
- **PDF**: must start with `%PDF-`, not encrypted, at most 80 pages. Decompression limits are set on the pypdf reader. A page with a content stream over 2 MB is rejected. Only text tables with clear column gaps are read. A scanned PDF gives no rows and a "manual review" warning.
- **DOCX**: XML is read with `defusedxml`. Only real tables become rows.
- **HTML**: scripts, styles, nav and footer are removed first.
- Duplicate column names, a row with values beyond the headers, a cell over 12000 characters, or more rows than the limit all raise an error and the job fails.
- Rows whose SKU starts with `EXAMPLE` are skipped.
- If no header is found, a warning is added instead of an error.

## Tests
`test_catalog_intake.py`: multiple sheets and formula rejection, mapping and CSV encoding, PDF table and scanned-PDF review, invalid files, zip-bomb limit, website tables. Hidden-sheet skipping and DOCX table reading are not clearly covered (unclear).

## Change notes
- 2026-11-25: First version of this document.
