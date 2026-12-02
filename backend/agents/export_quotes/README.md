# Export Quotes

> An internal tool for recording freight providers, freight rates and export sales quotes, and for checking the price maths. It never sends anything outside the company.
> Last verified against code: 2026-12-02

## What it does
An admin uses it to keep a list of freight providers, to save shipment requests, to record freight rates from those providers, and to build a sales quote on top of an approved supplier shortlist. The module works out the freight cost, the seller's total cost and the selling price. Every record starts as "Pending review" and a human must approve or verify it. The module sends no email and calls no outside service.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes, review rules, and the checks that block a sales quote |
| `pricing.py` | Data shapes for shipments, freight quotes and sales drafts, plus the price calculations |
| `migration.py` | One-off script that adds the two export tables, after taking a backup |

There is no `schema.sql` for this module. The tables are made only by `migration.py`.

## API routes
Prefix: `/api/v1/export-quotes`. Guard: `admin` (imported from `agents/buyer_intent/api.py`).
| Method + path | Purpose |
|---|---|
| `GET /summary` | Says "Connected" and the owner pricing policy (`profit_policy`) if the export tables exist. Returns 503 if they do not |
| `GET /records/{kind}` | Last 100 records of one kind (`provider`, `request`, `freight`, `sales`) |
| `GET /records/{kind}/{id}` | One record, with its audit history |
| `POST /providers` | Add a freight provider |
| `POST /requests` | Add a shipment request |
| `POST /freight` | Add a freight rate quote from a provider |
| `POST /sales` | Build a sales quote from a freight quote and an approved supplier shortlist |
| `POST /records/{kind}/{id}/review` | Approve, verify or reject a record |

## Background work
None. `backend/main.py` only mounts the router. It does not run the migration at startup either.

## Data it owns
Created by `migration.py` (not by the app at startup):
- `export_records` (one row per provider, request, freight quote or sales quote; the details are stored as JSON)
- `export_audit` (one row per event on a record)

It reads these tables from other modules: `buyer_match_shortlists` (and the candidates behind them), and the Operations tables (through `enforce_action` and `policy`): `ops_policy_versions`, `ops_evaluations`, `ops_decisions`.

## Settings (env vars)
None of its own. `migration.py` finds the database the same way as the rest of the backend (`TRADE_DATA_DIR`).

## Connections
- **Uses:** `agents/buyer_intent/api.py` (the `admin` check), `agents/buyer_matching` (shortlists and candidates), `agents/operations/api.py` (`enforce_action`, `policy`), `agents/supplier_discovery/storage.py` (database path, in the migration).
- **Used by:** only `backend/main.py` (mounts the router). The Next.js route `frontend/app/api/console/export-quotes/[...path]/route.ts` forwards browser calls to it.

## Console UI
- `frontend/components/console/ExportQuotes.tsx`, shown as the "Export Quotations" tab inside `BuyerDiscoveryManager.tsx`. Sales rows show the supplier and shortlist.
- `frontend/app/api/console/export-quotes/[...path]/route.ts` is the proxy. It only forwards GET and POST.

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_export_quotes.py` | Freight pricing bases, margin maths, currency and trade-term rules, the migration backup, review gates, and sales approval |

The same file also holds some buyer-discovery tests (international page evidence, crawl failure, SearXNG). They are not about export quotes.

To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_export_quotes.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/providers.md](context/providers.md) | Freight provider records |
| [context/quote-requests.md](context/quote-requests.md) | Shipment requests and matching verified quotes |
| [context/freight.md](context/freight.md) | Freight quotes, status, and review |
| [context/sales-records.md](context/sales-records.md) | Sales quotes, blockers and approval |
| [context/pricing-calc.md](context/pricing-calc.md) | How freight and selling prices are worked out |

## Known gaps

Related open questions: OQ-004, OQ-024, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The migration is a manual step. If nobody has run it, every route returns 503 ("require the verified-backup migration"). Whether the live database already has the tables is unclear from the code alone.
- The `admin` check used here does not test the request origin. The one in `supplier_discovery/api.py` does.
- No route can edit or delete a record. A rejected record cannot be reopened; the user must submit a new one.
- Only `USD` and `PKR` are allowed, and the origin country is always Pakistan.
- A sales quote cannot be created for a destination outside the target markets (Gulf countries, USA, EU; D-008) or an unknown one (422, "Destination: ..."). Old records are not changed. They show the same text as a blocker, so they cannot be approved.
- An extra charge on a sales draft can now carry its own `currency`. If it is missing, the draft currency is used. A different currency needs the draft's exchange rate, or the quote is refused.
- New index: `export_audit(record_id)`, added by the migration (also on databases that already have the tables).
- Nothing stops the person who made a record from approving it, and the shortlist check does not tie the freight destination, product or supplier price to the shortlist. See OQ-030 and OQ-031.
- Pricing method and band (2026-12-02, D-009): the method is always gross margin, and the margin must be 7-12 percent (422 otherwise). The Operations minimum can raise the floor inside 7-12. If the Operations minimum is outside 7-12, the quote shows a blocker until an admin publishes a corrected pricing policy. A saved quote that no longer fits the policy shows a blocker. The rules are in `core/profit_policy.py` (`read`, `effective_minimum`).
- Door-to-door delivery (2026-12-02, D-010): a sales quote can be approved only on DAP, DPU or DDP. The verified freight quote must itself include seller-paid `delivery`. On DDP it must also include `import_clearance` and `duties_taxes`. A manual line in the sales draft does not count as verified evidence. `door_to_door_blockers` in `api.py` makes these blockers. A draft can still be saved with blockers.
- Sales rows are labelled with the supplier and the shortlist number (for example "Supplier · shortlist #12"), not the freight forwarder. The console label is set in `ExportQuotes.tsx`.
- UI: `ExportQuotes.tsx` now has forms for every step, a blockers list, "Not binding - blockers", approve off while blockers exist, and audit history.