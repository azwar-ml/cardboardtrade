# Buyer Discovery — Lead management

> Last verified against code: 2026-12-02

## Purpose
How leads are stored, checked for duplicates and reviewed, and how admin settings are saved.

## How it works, step by step
1. `storage.py:save_lead` adds a lead and a source row. If the same source key already exists, it does nothing and reports a duplicate.
2. Before saving, `duplicates` compares the company name and website with leads and with the `buyers` table. SQL first keeps only leads with the same domain or a name key of a similar length (a 92 percent match cannot differ much in length), and buyers whose name is long enough. The fuzzy check runs on those rows only, and the matches are the same as checking every row (`test_perf_buyer_duplicates.py`). A website match, or a name match of 92 percent or more, counts. A lead with matches is saved as "Duplicate", otherwise "Pending Review". The matches are stored on the lead.
3. A person calls `POST /leads/{id}/review` with approve, reject, duplicate or reopen. The status becomes Approved, Rejected, Duplicate or Pending Review. An activity row records who did it and the note.
4. Approving can link the lead to an existing buyer (`linked_buyer_id`). Linking only works with approve, and the buyer must exist. The buyer's own country must be in the target markets (Gulf, UK, USA or EU, D-008) and known (`geography.buyer_row_block`, which uses `buyer_market`). Otherwise the reply is 422 with the reason.
5. If the caller sends `expected_updated_at` and it no longer matches, the call fails with 409.
6. `POST /settings` saves the scope. The old and new settings go through `enforce_configuration` in the operations module, which can block the change.
7. `POST /automation/resume` needs `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED=1`, a "scheduled" scope, and a passing readiness check. Resume also goes through the operations check. Pause does not.

## Key code
| Where | What |
|---|---|
| `storage.py:save_lead` | Insert lead, source and activity |
| `storage.py:duplicates` | Name and website match |
| `api.py:review` | Review decision |
| `api.py:admin` | Login and role guard |
| `management.py:Settings` | All settings and their limits |
| `management.py:attach` | Settings, automation, activity and buyers routes |

## Data it reads and writes
- Writes `buyer_discovery_leads`, `buyer_discovery_sources`, `buyer_discovery_activity`, `buyer_discovery_schedule`.
- Reads `buyers` for duplicates and linking.
- Lead creation is automatic. Review and settings changes are done by a person.

## Rules, guards and edge cases
- Any signed-in user can use GET routes. All other methods need the `admin` role.
- Settings limits: lead limit 1-10, queries 1-3, pages 1-10, timeout 30-600 seconds, interval 1 hour to 30 days (default 48 hours), up to 20 allowed domains. Domains must be plain names. They are lower-cased and "www." is removed.
- Approving a lead does not create a buyer record. It only links to one that exists.
- Contact email and phone found on the page are stored on the lead.

## Tests
`test_buyer_management.py`, `test_buyer_discovery.py` and `test_perf_buyer_duplicates.py` (same matches as the old full scan). The operations approval path: not confirmed here.

## Change notes
- 2026-11-25: First written from the current code.
- 2026-12-01: `duplicates` pre-filters rows in SQL before the fuzzy check. Results unchanged.
