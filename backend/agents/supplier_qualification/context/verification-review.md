# Supplier Qualification — Rule checks and admin review

> Last verified against code: 2026-11-29

## Purpose
Decide, with plain rules and no AI, how well the evidence supports a lead's claims. Then let an admin record a decision.

## How it works, step by step
1. `verification.verify(lead, evidence)` goes through 8 categories: identity, address, contact, products, manufacturing, registration, certification, export.
2. For each category it looks at each evidence item that mentions the company name.
3. Identity, address, contact and products are "supported" if the lead's own values (name, city, email and phone, product list) all appear in the text. The other four use word patterns (for example "manufacturer", "export", "SECP", "ISO").
4. A different company name on the supplier's own site, or a different city, counts as a conflict.
5. Result per category: **Conflicting** if any conflict. **Supported** only if an independent source (not the supplier's own site) supports it. **Partially Supported** if only other kinds of sources match. Otherwise **Unverified**.
6. An evidence coverage score is the share of categories Supported (full) or Partially Supported (half), as a percentage. Risk flags list every category that is not Supported.
7. Admin calls `POST /jobs/{id}/review` with a status (Reviewed, Documents Requested, Rejected, Pending Admin Review) and a note.

## Key code
| Where | What |
|---|---|
| `verification.py:verify` | All rule checks |
| `verification.py:OFFICIAL` | Registry links for manual checks (SECP, FBR, IAF CertSearch) |
| `api.py:review` | Review route |

## Data it reads and writes
Writes the report inside `qualification_jobs.report` (automatic). The review writes `review_status`, `review_note`, `reviewed_by`, `reviewed_at` (human action) and adds a "Qualification review" row to `discovery_activity` with the before and after values.

## Rules, guards and edge cases
- The score measures available evidence. It is not legal proof. Registration and certification are never marked fully verified from a registry home page or search snippet. The report links to the official sites for manual checking.
- Review needs a Completed job (409 otherwise).
- Review goes through the operations approval gate (`enforce_action`, `supplier_qualification`).
- `verify` text checks are simple substring or word-pattern matches, so wording can cause false matches or misses (limit of the design).

## Tests
`test_qualification.py`. Review-gate behaviour is covered mainly through `operations` tests (not checked in detail).

## Change notes
- 2026-11-25: First version of this document.

## Automatic queue selection (2026-11-29)
- The queue looks at pending-review leads that have no queued or running job and no current completed report (the report is newer than the lead and its latest source). It takes the first 500 of those, then creates at most `batch_size` jobs.
