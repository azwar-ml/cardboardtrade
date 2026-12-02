# Buyer Matching — Inventory sourcing

> Last verified against code: 2026-12-01

## Purpose
Decide which supplier offers can be trusted when matching. Only real, published, recently confirmed offers count as "verified".

## How it works, step by step
1. `inventory.offers` reads every row in `catalog_products`. A request that needs the answer for many jobs (job list, summary, shortlists, sync) calls it once and shares the result through the `state` dict of `service.get_job`. Inside one call the supplier row and the supplier eligibility reasons are read once per supplier, not once per product.
2. It checks the **publication proof**: the row must come from a catalog import that an Admin published, with a content hash and a "Published" audit entry. Demo or unproven rows get a blocking reason.
3. It checks the supplier exists and calls `supplier_stock_monitor.domain.eligibility` for blocking reasons (for example an excluded or opted-out supplier).
4. It finds the stock watch for the product. It loads the latest stock record with `domain.inventory` and its freshness with `domain.freshness`.
5. Stock counts as confirmed only if there is a real, non-simulated, non-quarantined incoming message, an Approved stock proposal for it, and the record is current and younger than `fresh_days` (default 7).
6. Offers past `valid_until`, or marked "Unavailable", are blocked. A missing validity or unit is "uncertain".
7. Price is shown only if `price_confirmed_at` is inside the freshness limit.
8. Each offer gets a `version` fingerprint. `inventory.version` combines them with the latest inventory-related event id, so a job knows if stock changed.
9. `inventory.status` gives the summary: `VERIFIED_INVENTORY_AVAILABLE` or `NO_VERIFIED_INVENTORY`, with counts.

## Key code
| Where | What |
|---|---|
| `inventory.py:offers` | Builds and classifies all offers |
| `inventory.py:version` | Fingerprint for stale checks |
| `inventory.py:status` | Dashboard summary |
| `supplier_stock_monitor/domain.py` | `eligibility`, `inventory`, `freshness`, `timestamp` |

## Data it reads and writes
Read-only. Reads `catalog_products`, `catalog_rows`, `catalog_jobs`, `catalog_audit`, `vendors`, `stock_watch`, `stock_messages`, `stock_proposals`, `items` (count only). It writes nothing.

## Rules, guards and edge cases
- The old `items` table is never used as an offer. It is only counted as "excluded legacy items".
- A catalog row must match its supplier, import job and source row. A mismatch is blocked.
- Verified means: no blocking reasons, stock confirmed, and nothing uncertain.
- Offer details are shown to admins only on `GET /inventory`.
- Note: `inventory.py` does **not** call `domain.sync_watch`. The stock monitor itself calls `sync_watch` (in its API and workflow code), and that creates the stock watch rows this module reads. So matching depends on the stock monitor having run first.
- Database triggers add rows to `buyer_match_events` whenever catalog, stock, vendor or qualification rows change. See the invalidation file.

## Tests
`test_buyer_matching.py`: `test_inventory_eligibility_demo_publication_expiry_staleness_and_supplier`, `test_inventory_rejects_cross_supplier_sources_and_quarantine`, `test_inventory_pending_update_and_permission_approval_bypass`, and `test_authorization_and_zero_inventory`.

## Change notes
- 2026-11-25: Initial write-up from code.
