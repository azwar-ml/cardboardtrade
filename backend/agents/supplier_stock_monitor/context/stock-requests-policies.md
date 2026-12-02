# Supplier Stock Monitor — Stock requests and policies

> Last verified against code: 2026-11-29

## Purpose
This part decides which suppliers may be contacted, which products are watched, how fresh each product's stock information is, and how an enquiry ("stock request") moves through its life.

## How it works, step by step
1. An Admin turns on monitoring for a supplier with POST `/suppliers/{id}/policy`. A note of at least 3 characters is required. Turning on monitoring also runs an Operations configuration check (`enforce_configuration`).
2. The Admin records a contact (`/suppliers/{id}/contacts`) with a reference note. The contact must be marked **confirmed**.
3. `sync_watch` adds a `stock_watch` row for every product (in `items` or `catalog_products`) of any supplier with monitoring on. It runs when the options, inventory or policy routes are called, and at the start of each monitoring cycle.
4. The Admin creates a request (POST `/requests`) choosing the supplier, contact and 1 to 30 products. `communications.create_request` checks the rules below, saves the request with a random thread code (`CPST-...`) and writes the first draft email.
5. The Admin approves and dispatches the draft (see email-safety-switches.md). The request becomes "Awaiting Reply", and follow-up dates are set using business days (weekends skipped by default; the code uses a UTC+5 clock).
6. When a reply arrives, the request becomes "Reply Pending" and unsent follow-ups are cancelled. After the reply is read it becomes "Under Review". When all proposals are decided it becomes "Completed".
7. The Admin can close, cancel, or schedule a follow-up (POST `/requests/{id}/action`; needs the current `version`).

## Who may be contacted (`domain.eligibility`)
All of these must hold, otherwise a list of reasons is returned and the action is refused:
- The supplier's status is `active`.
- The supplier has a completed, **Admin-reviewed** identity check from Agent #2 (Supplier Qualification) that found the identity "Supported".
- Monitoring is enabled and the supplier is not excluded or opted out.
- If a contact is involved: it belongs to this supplier, is confirmed, and is not marked do-not-contact.

## Request rules (`create_request`)
- No repeated product in one request. Each product must belong to the chosen supplier.
- No overlap with another open request for the same supplier (also enforced by a unique index).
- At most one new enquiry per supplier within `contact_days` (supplier policy, else the setting, default 7).

## Freshness (`domain.freshness`)
Each watched product gets one state. The first matching rule wins:
Unavailable, Expired (quote valid-until date passed), Under review (a pending proposal exists, or the inventory changed since the last confirmation), Awaiting supplier confirmation (never confirmed, or a request is open), Expired (older than the expiry days), Stale (older than the fresh days), Approaching re-verification, Fresh.
The number of fresh days comes from, in order: the product, the supplier policy, the category setting, the global setting (default 14). Defaults: warning 3 days, expire 30 days.
`confirmed_stock` is true only when the state is Fresh, availability is Confirmed and quantity is above 0.

The database view `stock_inventory_freshness` (installed by `install_view`) repeats the same logic in SQL so other agents can read it. The two copies must stay in sync by hand.

## Used by other modules
`backend/agents/buyer_matching/inventory.py` imports `domain` and calls `eligibility`, `inventory` and `freshness`. It uses them to ignore stock from ineligible suppliers and to judge freshness when matching buyers to stock. Changing these functions changes buyer matching.

## Key code
| Where | What |
|---|---|
| `domain.py:eligibility` | Who may be contacted |
| `domain.py:sync_watch` | Creates watch rows for monitored suppliers |
| `domain.py:inventory` | Combines a watch row with the live product data and a version string |
| `domain.py:freshness` | The freshness state |
| `domain.py:business_after` | Follow-up date maths |
| `communications.py:create_request`, `add_draft`, `followups` | Request creation, drafts, follow-up drafts |
| `api.py:request_action`, `policy`, `contact` | Admin actions |
| `workflow.py:run_cycle` | Periodic cycle |

## Data it reads and writes
Writes `stock_policies`, `stock_contacts`, `stock_watch`, `stock_requests`, `stock_messages` (drafts), `stock_audit`. Reads `vendors`, `items`, `catalog_products`, `qualification_jobs`, `discovery_leads`, `stock_settings`. All of these writes are triggered by an Admin action, except `sync_watch` and automatic follow-up drafts (which are drafts only).

## Rules, guards and edge cases
- Clearing an opt-out or a do-not-contact flag through these routes is refused. Documented re-consent is required (so it cannot be done here).
- Opting out or excluding a supplier cancels its open requests and unsent drafts.
- A policy cannot be changed while a message is "Dispatching".
- Follow-ups: the first after 3 business days and the second after 7 (settings), at most 2 (`max_followups`). A follow-up draft is skipped if a reply is being processed or another draft is waiting.
- If a reply says "unsubscribe", "do not contact", "stop emailing" or "opt out", the supplier is automatically marked opted out (`workflow.propose`). Text like "not interested" marks the request "Declined".
- With `automatic_drafts` on, the cycle creates drafts for stale products, but only if a past Admin edited that supplier's policy (that Admin is used as the owner).

## Tests
`backend/tests/test_stock_monitor.py`. Whether the SQL view and the Python freshness logic are tested against each other: unclear.

## Change notes
- 2026-11-25: First written from the code.

## Eligibility and follow-up timing (2026-11-29)
- Location check: lead country (latest verification job), approved portal company country with a facility address, or `vendors.country` when that column exists. All evidenced countries must be Pakistan or PK. A blank value is ignored. If nothing is evidenced, the supplier is not eligible.
- After a send, `next_followup_at` is counted from the actual send time, not from the previous send.
