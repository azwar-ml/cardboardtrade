# How the system fits together

Detailed designs:

- [As-built system design](AS_BUILT_SYSTEM_DESIGN.md) — code-verified current architecture, scraper flows, workers, data, trust boundaries, and known gaps.
- [Target overall system design](TARGET_SYSTEM_DESIGN.md) — proposed production architecture and phased migration from the current implementation.
- [Three-server growth plan](THREE_SERVER_GROWTH_PLAN.md) — storefront, Rust research service, and trade operations with improved buyer/supplier discovery.
- [Discovery code gap review](DISCOVERY_CODE_GAP_REVIEW.md) — current implementation gaps against Pakistan-only suppliers and non-Asian bulk buyers.
- [Microservices readiness](MICROSERVICES_READINESS.md): what blocks running on several servers, the stages to get there, and the 2026-11-29 issue register.
- [Code graph](code-graph.md): how to build and read the graphify map of the code.

> Last verified against code: 2026-11-25

## The big picture
There are two apps and one database file.

```
 Browser
   │
   ▼
 frontend/  (Next.js, port 3000)
   ├─ public website (app/page.tsx)
   ├─ console pages (app/console/...)  ── reads/writes trade.db directly (better-sqlite3)
   └─ proxy routes app/api/console/<agent>/[...path]
             │  forwards the request plus the cp_session cookie
             ▼
 backend/  (FastAPI, port 8000)
   ├─ main.py: runs migrations, then recovery, then starts workers and schedulers
   ├─ agents/<10 agents>: each one has its own routes under /api/v1/<prefix>
   └─ buyer_foundation/: shared pieces for the buyer agents
             │
             ▼
 frontend/data/trade.db  (one SQLite file shared by both apps; TRADE_DATA_DIR can move it)
```

## The 10 agents
- **Supplier side:** they find suppliers and keep their stock up to date.
  - `supplier_discovery` finds manufacturers on the web.
  - `supplier_qualification` checks them with research and AI.
  - `supplier_catalog_intake` reads their catalog files into products.
  - `supplier_stock_monitor` emails them for stock updates and reads their replies.
- **Buyer side:** they find buyers and serve them.
  - `buyer_discovery` finds companies that might buy.
  - `buyer_intent` spots signs that they want to buy now.
  - `buyer_rfq` takes in their requests for quotes.
  - `buyer_matching` matches those requests to supplier stock.
  - `export_quotes` prices the export (freight and sales).
- **Across both sides:** `operations` holds the pricing and compliance rules, the audit trail, and the "is this action allowed?" checks that the other agents call.

## Shared pieces other modules lean on
These live inside particular agents today, but everyone uses them. See the open questions about moving them.
- **DB connection and the login check:** `backend/agents/supplier_discovery/storage.py` and `api.py` (`admin`). Note that buyer_discovery, buyer_rfq and buyer_intent each keep their own copy of the login check, with slightly different rules (OQ-002).
- **Gemini AI calls, quotas and budget:** `backend/agents/supplier_qualification/gemini.py`.
- **Web search and safe page fetching:** `backend/agents/supplier_discovery/providers.py`, `safety.py`.
- **"Is this allowed?" checks:** `backend/agents/operations/api.py` (`enforce_configuration`, `enforce_action`).
- **Buyer events, permissions and audit:** `backend/buyer_foundation/`.

## Safety defaults
- Tests block live calls to Resend, SerpAPI and Google AI (`backend/tests/conftest.py`).
- Real email only goes out when several `STOCK_*` switches are all turned on. See `backend/agents/supplier_stock_monitor/context/email-safety-switches.md`.
- Most agent results wait for a human to review them before they become business data.

More detail: [shared-db.md](shared-db.md), [backend/README.md](../../backend/README.md), [frontend/README.md](../../frontend/README.md).
