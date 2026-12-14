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
None. `backend/main.py` mounts the router. The release initializer
`python -m core.initialize` runs the explicit export migration before services
start. The standalone command remains available for controlled maintenance.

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
- The record creator can also approve it. See OQ-030. D-022 binds the delivered Incoterm named place, product and supplier pricing to the reviewed requirement and shortlist.
- Pricing method and band (2026-12-02, D-009): the method is always gross margin, and the margin must be 7-12 percent (422 otherwise). The Operations minimum can raise the floor inside 7-12. If the Operations minimum is outside 7-12, the quote shows a blocker until an admin publishes a corrected pricing policy. A saved quote that no longer fits the policy shows a blocker. The rules are in `core/profit_policy.py` (`read`, `effective_minimum`).
- Door-to-door delivery (2026-12-02, D-010): a sales quote can be approved only on DAP, DPU or DDP. The verified freight quote must itself include seller-paid `delivery`. On DDP it must also include `import_clearance` and `duties_taxes`. A manual line in the sales draft does not count as verified evidence. `door_to_door_blockers` in `api.py` makes these blockers. A draft can still be saved with blockers.
- Sales rows are labelled with the supplier and the shortlist number (for example "Supplier · shortlist #12"), not the freight forwarder. The console label is set in `ExportQuotes.tsx`.
- UI: `ExportQuotes.tsx` now has forms for every step, a blockers list, "Not binding - blockers", approve off while blockers exist, and audit history.
## Private quote pilot

Start Store with `CARDBOARD_QUOTE_PILOT=1`, a configured `CARDBOARD_PILOT_MINIMUM_MARGIN` inside the owner band, providers disabled and mock email. **Product margins** in the console lets a Supplier Manager or Super Admin set a floor per published product. A saved product floor overrides the default for that product. If a shortlist uses multiple products, the exported quote must pass each applicable floor. Only Super Admin can read the written supplier and freight quotes or approve an export quotation.

1. Open **Buyer RFQ Triage → RFQ Inbox**. Create or select the buyer's RFQ, then use **Upload & Processing** to attach the buyer's CSV, XLSX or text PDF. Review extraction, confirm the named delivery point, then approve the matching shortlist.
2. Open **Export Quotations → Freight rates**. Use the product on the approved shortlist and the full reviewed delivery point, including country, for both the delivery location and the named place on DAP, DPU or DDP. Save the provider's written quote details, select the saved record, and use **Attach original freight quote** before verifying the rate.
3. In **Export Quotations → Profit & quotations**, save the draft with the approved shortlist, verified freight rate and supplier quotation details. Verify the original supplier quote against the entered per-piece price and currency (USD or PKR). Every selected allocation must have that same verified price and currency. If the supplier revises the price, review the revised stock or catalog evidence and approve a fresh shortlist. Select the draft and use **Attach original supplier quote**.
4. On that draft, select **Designate as pilot quote** and then approve it with a reason. The application checks the full quote again at approval, including freight country and delivery point from the reviewed buyer requirement, and records the applicable floor and product overrides. Only the designated draft can approve in pilot mode. General Operations quote authorization remains blocked. If Super Admin rejects the designated draft before approving it, open a valid replacement and select **Replace rejected pilot draft**. The audit history keeps both draft references. A pilot that already approved a quote cannot approve a second one.

Written source files are limited to 10 MB and are served as downloads to authorized admins. Back up the private `export-quote-sources/` directory alongside SQLite. Attach the original before reviewing its record. The record retains one immutable original. Create a fresh record for revised commercial evidence.
