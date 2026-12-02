# Supplier Discovery — Lead review and duplicates

> Last verified against code: 2026-11-29

## Purpose
Every found supplier becomes a "lead" that a human must review. This part also stops the same company being saved twice.

## How it works, step by step
1. A lead arrives from a job (source type "Automated Discovery") or from the website "Selling request" form (source type "Website Submission", through `sync_submissions`, which copies `enquiries` rows not yet linked).
2. `save_lead` first checks `discovery_sources.source_key`. If the same source was already saved, it only refreshes dates and logs "Duplicate linked".
3. Otherwise `matches` compares the new data to all `discovery_leads` and all `vendors` by: company name (letters and numbers only, ignoring case), website domain, and business email.
4. If an earlier lead matches, no new lead is made. Empty fields on that lead are filled in, but only if it is still Pending Review. Reviewed facts are never overwritten.
5. If nothing matches, a new lead is created as "Pending Review". If a vendor matches, the match is stored in `duplicate_matches` as a warning.
6. A source row and an activity row are always added.
7. An admin uses `POST /leads/{id}/review` with an action: `review` (Reviewed), `dismiss` (Dismissed), `duplicate` (Duplicate), `reopen` (Pending Review).

## Key code
| Where | What |
|---|---|
| `storage.py:save_lead` | Saves a lead or links a duplicate |
| `storage.py:matches` | Finds duplicate leads and vendors |
| `storage.py:key`, `domain` | Normalise names and websites |
| `storage.py:sync_submissions` | Imports website "Selling request" enquiries |
| `api.py:review` | Review actions |
| `api.py:leads`, `detail` | List and detail views |

## Data it reads and writes
Reads `discovery_leads`, `vendors`, `enquiries`. Writes `discovery_leads`, `discovery_sources`, `discovery_activity`. Every review is saved in `discovery_activity` with the admin's email. Saving from a job is automatic; status changes are done by a human.

## Rules, guards and edge cases
- Lead statuses: Pending Review, Reviewed, Dismissed, Duplicate.
- `duplicate` needs exactly one target: another lead or a vendor. It cannot point to itself. The target must exist.
- Linking a vendor is allowed on `review` (qualification), but not together with a lead id.
- The review runs in one database transaction (`BEGIN IMMEDIATE`).
- Name-only matching can give false matches (two firms with the same name) and misses spelling differences. The match is a hint; a human decides.
- The list filter for "product" is a plain text search of the stored products field.
- Leads are "unverified": the summary calls the mode "unverified leads". Checking them is the job of Supplier Qualification.

## Tests
`test_discovery.py`, `test_supplier_ecosystem.py`.

## Change notes
- 2026-11-25: First written from the code.

## Duplicate matching rules (2026-11-29)
- A lead or vendor matches on company name key, website domain, or business email (compared lower case).
- The name key is letters and digits a-z, 0-9 only. If it is empty the name is ignored, so two Urdu-only names no longer merge.
- Lead lookups use indexes on `name_key`, `domain` and lower(trim(email)). The result is the same as the old full scan for non-empty keys.
