# Open questions

These are things we haven't decided yet: architecture choices, possible bugs, and decisions we've put off. They're written in plain English.

**How to use this file**
- New question: give it the next `OQ-0xx` number and add it under the right heading with **Status: Open**.
- Decided: change the status to **Decided → D-0xx** and write the decision in [DECISIONS.md](DECISIONS.md). Keep the question here so the history stays.
- "Suspected bug" means a doc writer saw it while reading the code. Nobody has proved it with a test yet.

Seeded on 2026-11-25 from the first full documentation pass.

---

## A. How the code is organised

### OQ-001: Shared code lives inside individual agents
- **What we found:** Almost every module uses some code that sits inside one particular agent:
  - `supplier_discovery` has the database connection, the login checks and web search.
  - `supplier_qualification/gemini.py` is the gateway for all AI calls.
  - `operations` has the "is this allowed?" checks.
- **Why it matters:** As the code grows, nobody will guess that buyer agents depend on a supplier agent. One change there can break everything.
- **Options:**
  - (a) Move the shared parts into a new `backend/core/` package.
  - (b) Leave them where they are, and only document them.
- **Status:** Partly done 2026-11-29 (option a). `backend/core/` now holds the DB connection, the env-first secret reader, the service-role switches and migrations, and the old import paths re-export them. Still inside agents: the admin check (`supplier_discovery/api.py`), the Gemini gateway, `enforce_action` (operations), and the M49 geography helpers (`buyer_discovery/geography.py`). Move those next. See [MICROSERVICES_READINESS.md](architecture/MICROSERVICES_READINESS.md).

### OQ-002: Three copies of the "admin" check, with different rules
- **What we found:**
  - `supplier_discovery`, `buyer_discovery` and `buyer_rfq` each have their own `admin` check. Only the supplier one checks where the request came from (Origin).
  - The buyer copies let *any* signed-in user read data. Only changes need an admin.
  - `export_quotes` borrows the buyer_intent check.
  - The Origin check also lets requests with no Origin header through.
- **Why it matters:** Who can see what should be one clear rule. It shouldn't change from agent to agent.
- **Options:**
  - (a) One shared check, with a clear rule per route.
  - (b) Keep the separate checks but write down the intended rule for each.
- **Status:** Open

### OQ-003: Frontend proxy routes repeat code, and six of them don't check login
- **What we found:**
  - Each `frontend/app/api/console/<agent>/[...path]/route.ts` copies the same forwarding code.
  - They read 6 different backend URL settings.
  - The buyer-discovery, export-quotes, buyer-rfq, buyer-intent, buyer-matching and operations proxies don't check login or role. They leave that to the backend.
- **Why it matters:** The code is duplicated, and the security checks are inconsistent.
- **Options:**
  - (a) One shared proxy helper, using one URL setting and the same login check everywhere.
  - (b) Keep relying on the backend checks.
- **Status:** Frontend part done 2026-11-29 (option a): one helper `frontend/lib/trade/backend-proxy.ts`, `BACKEND_URL_<SERVICE>` settings, sign-in check on every proxy. The old URL names still work. Still open: whether to retire the old names.

### OQ-004: Database tables are created in three different ways
- **What we found:** Some modules use `schema.sql`, some use an inline `migrate()` function, and `export_quotes` uses `migration.py`. **Nothing runs the export_quotes migration at startup.** On a fresh database, every export route returns an error (503).
- **Why it matters:** New tables can quietly go missing.
- **Options:**
  - (a) Use one pattern everywhere, run every migration from `main.py`, and add a test that checks all tables exist.
  - (b) At least add export_quotes to startup.
- **Status:** Open

### OQ-005: supplier_stock_monitor does too many jobs
- **What we found:**
  - It is about 3,000 lines and covers stock requests, free-form email drafts, an email inbox ("workspace") and RFQ handling.
  - `workflow_console.py` is about buyer RFQs and intent, not stock.
  - `email_workspace.py` writes directly into the `buyer_rfq` tables, using its own simple RFQ reader.
- **Why it matters:** Email and RFQ logic now lives in two places, so a fix in one can be missed in the other.
- **Options:**
  - (a) Split out an `email` module and move the RFQ parts into `buyer_rfq`.
  - (b) Leave it, and document the overlap.
- **Status:** Open

### OQ-006: buyer_matching reads other agents' tables directly
- **What we found:** `buyer_matching/requirements.py` runs SQL straight against `buyer_rfq_workflow`, `buyer_intent_reviews` and `enquiries`.
- **Why it matters:** If those agents rename a column, matching breaks without warning.
- **Options:**
  - (a) Each agent exposes a small "read" function that matching calls.
  - (b) Keep the SQL, and add tests that would catch a column change.
- **Status:** Open

### OQ-007: Two ways of running background work
- **What we found:**
  - Most workers are asyncio tasks started in `main.py`'s lifespan. buyer_discovery uses `register(app)` instead.
  - buyer_matching starts run jobs twice: once from the route's background task and once from its worker loop.
- **Why it matters:** Jobs may run twice, or behave differently when the app restarts.
- **Options:**
  - (a) Use one pattern for all workers.
  - (b) Keep both, and document when to use each.
- **Status:** Open

### OQ-008: Code that looks unused or out of date
- **What we found:**
  - `backend/agents/workflow.py` (unused).
  - `backend/agents/mock_catalog.py` (still lists agents as mock).
  - Parts of `buyer_foundation` are never used: `interfaces.py`, `BuyerProviderConfig`, the `buyer_workflow_runs` table, most prompts, and `append_event` (which only tests call).
  - (Done 2026-11-29: the unused `frontend/components/console/BuyerDiscovery.tsx` and `BuyerRFQDashboard.tsx` were deleted.)
  - `backend/storage/` contains only empty crawlee folders.
  - The repo root holds a stray `node_modules/`, `storage/` and `tsconfig.tsbuildinfo`.
  - Note: `buyer_discovery/workflow.py` **is** used.
- **Why it matters:** Dead code confuses new readers and the AI.
- **Options:**
  - (a) Confirm each item, then delete it in a separate change.
  - (b) Keep the items that are planned for future use, and label them.
- **Status:** Open

## B. Settings and environment

### OQ-009: Settings missing from `.env.example`, plus inconsistent Gemini key use
- **What we found:**
  - These settings are read by the code but missing from `backend/.env.example`:
    - `BUYER_DISCOVERY_LIVE_ENABLED`, `_AI_AUTHORIZED`, `_SCHEDULE_AUTHORIZED`
    - `CATALOG_GEMINI_KEY_NAME`
    - `CATALOG_GEMINI_FREE_TIER_CONFIRMED`
  - `DISCOVERY_SEARCH_PROVIDER` is in the example, but no code reads it.
  - The three `BUYER_*` foundation settings are never read.
  - Gemini settings are read from `backend/.env` directly. Everything else is read from the process environment.
  - Catalog intake and stock monitor refuse Gemini key slot 3 but accept slots 4–15. The example file says 4–15 are unused.
  - Buyer discovery, intent and matching all use key 1. They share quota with supplier evaluation.
- **Why it matters:** Someone setting up a new environment won't know which settings exist. AI quota can also run out unexpectedly.
- **Options:**
  - (a) Make `.env.example` the complete list, and give each agent group its own key slot.
  - (b) Document the current behaviour only.
- **Status:** Open

### OQ-010: The default search reserve is bigger than the monthly limit
- **What we found:** `DISCOVERY_RESERVED_SEARCHES` defaults to 50, but `DISCOVERY_MONTHLY_SEARCH_LIMIT` defaults to 20.
- **Why it matters:** Unclear. Either it's a typo, or it's meant to block automatic searches.
- **Status:** Open

### OQ-011: The backend runs on Python 3.9, which has reached end of life
- **What we found:** The test run warns that google-auth will stop supporting Python 3.9.
- **Options:**
  - (a) Upgrade the venv to 3.11 or 3.12 and re-run all tests.
  - (b) Stay on 3.9 for now.
- **Status:** Open

## C. Safety, email and permissions

### OQ-012: Two different email-sending paths
- **What we found:**
  - Stock enquiries and free-form drafts send email in different ways.
  - Their daily limits are set differently: one is a setting (default 10), the other is fixed at 10 per day in code.
  - Drafts have **no mock path**, so they can't be tested in the default safe mode.
  - The same person can request a draft *and* approve it.
- **Why it matters:** Email is the riskiest action in the system, so its rules should live in one place.
- **Options:**
  - (a) One sending service with one limit, a mock mode, and a rule that the requester can't approve their own draft.
  - (b) Document the two paths and leave them.
- **Status:** Open

### OQ-013: Attachment malware scanning is optional
- **What we found:**
  - The scan only runs if `clamscan` is installed. Otherwise files are silently accepted, unless `STOCK_REQUIRE_MALWARE_SCAN=true`.
  - Draft attachments are never scanned.
  - Releasing a file from quarantine stores a note, but nobody verifies it.
- **Why it matters:** A bad attachment could get in.
- **Question:** Does production have a scanner? Should the scan be required by default?
- **Status:** Open

### OQ-014: The "is this allowed?" check lets actions through by default
- **What we found:**
  - `enforce_action` allows an action, without recording it, when there is no compliance policy or no rule for that action.
  - Saving a compliance policy isn't itself checked (pricing policy saves are).
  - `email_workspace.py` and `workflow_console.py` never call the check.
- **Options:**
  - (a) Block by default.
  - (b) Allow by default, but always write an audit record.
- **Status:** Open

### OQ-015: Any signed-in user can export vendor costs
- **What we found:** `/api/console/inventory/export` only needs a login, but the file shows vendor names and the cost build-up. Sales users can download it.
- **Question:** Should this be admin only?
- **Status:** Open

### OQ-016: Session clean-up and weak demo passwords
- **What we found:**
  - Expired login sessions are never deleted.
  - In development, the console falls back to weak demo passwords if the password settings are missing.
  - All sales users share one password setting.
- **Status:** Open

## D. Suspected bugs (please confirm with a test before fixing)

### OQ-017: List of suspected bugs found while documenting
| # | Where | What looks wrong |
|---|---|---|
| 1 | `supplier_stock_monitor/email_workspace.py` `extract_rfq` | Both branches set the status to "Needs Review", so an attachment failure never changes the status |
| 2 | `buyer_discovery/jobs.py` | After saving, it resets leads to "Pending Review", which may undo a "Duplicate" mark |
| 3 | `buyer_discovery` jobs table | The `failed` and `skipped` columns are never filled in |
| 4 | `frontend/components/console/BuyerRFQDashboard.tsx` | Deleted 2026-11-29 (file was unused) |
| 5 | `frontend/components/console/BuyerDiscovery.tsx` | Deleted 2026-11-29 (file was unused) |
| 6 | `buyer_matching` | A "Needs Clarification" decision can't be cleared by any route |
| 7 | `buyer_rfq` clarification "local" export | It may write an empty `To:` line if the RFQ has no buyer email |
| 8 | `supplier_catalog_intake/workflow.py` | The worker loop has no error handling, so one unexpected error could stop the worker |
| 9 | `supplier_stock_monitor` summary | `buyer_linked` is always 0 |
| 10 | `supplier_discovery` `POST /provider/check` | It requires a request body it never uses |
| 11 | `frontend/lib/trade/sendout.ts` | Its comment mentions SMTP, but mail only writes `.eml` files and no SMTP setting exists |
- **Status:** Open. Fix each one in a small task with a test first.

## E. Product and behaviour choices

### OQ-018: RFQ intake limits
- **What we found:**
  - The `buyer_rfq` upload accepts only CSV, XLSX and PDF, even though the shared parser handles DOCX and TXT.
  - RFQ extraction uses no AI at all (`gemini_enabled: false`).
- **Question:** Is this on purpose for now, or should we add DOCX and TXT, and AI help?
- **Status:** Open

### OQ-019: Some caches and usage logs grow forever
- **What we found:**
  - The catalog AI cache never expires. The qualification cache expires after 7 days.
  - The AI usage tables keep growing, and the summary only shows the last 100 rows.
  - Exchange rates have no "too old" check.
- **Question:** What should the retention rules be?
- **Status:** Open

### OQ-020: Stock freshness rules are written twice
- **What we found:** The same rules exist in Python (`supplier_stock_monitor/domain.py`) and in a SQL view. No test checks that the two match.
- **Options:**
  - (a) Keep one source of truth.
  - (b) Add a test that compares the two.
- **Status:** Open

### OQ-021: How do real vendor uploads get published?
- **What we found:** In the frontend, only `publishDemoUpload` turns checked rows into items, and it only accepts demo uploads. Real publishing may happen in the backend catalog intake, but that isn't clear.
- **Status:** Open

### OQ-022: Duplicate detection is basic
- **What we found:**
  - Supplier leads are matched only by company name, domain and email.
  - Marking a lead "Duplicate" only links the two leads. It doesn't merge their data.
- **Question:** Is that good enough, or do we need fuzzy matching and a merge step?
- **Status:** Open

### OQ-023: Route-prefix risk in operations
- **What we found:**
  - `operations/api.py` and `operations/legacy.py` share the `/api/v1/operations` prefix.
  - No routes clash today. But a future `GET /legacy/summary` would be caught by the `/{agent}/summary` route.
- **Options:**
  - (a) Move legacy routes to their own prefix.
  - (b) Document the rule.
- **Status:** Open

## F. Testing

### OQ-024: Gaps in testing
- **What we found:**
  - The frontend has no unit-test runner and no `typecheck` npm script. It only has lint and Playwright QA scripts, and we didn't check whether those still pass.
  - Some test files are named after the wrong module. For example, `test_export_quotes.py` also contains buyer-discovery tests.
  - The doc writers found behaviours with no clear test:
    - catalog DOCX tables, hidden sheets, chunked uploads and the review gate
    - webhook timestamp expiry
    - the "scanner required" setting
- **Options:**
  - (a) Add Vitest and a `typecheck` script.
  - (b) Rename and split the test files.
  - (c) Add the missing tests.
- **Status:** Open

### OQ-025: Prospect buyers can receive sendouts
- **What we found:** `frontend/lib/trade/match.ts` only skips buyers with status "blocked". A buyer with status "prospect" (not yet a real, active customer) is matched and can be put into a sendout.
- **Why it matters:** We may email companies we have never had contact with, without a rule about that.
- **Options:**
  - (a) Only send to "active" buyers.
  - (b) Allow prospects, but show them clearly and make staff tick them on purpose.
- **Status:** Open. (On 2026-11-29 we only added the country check. The status rule was left as it was.)

### OQ-026: The public enquiry form has no rate limit or CAPTCHA
- **What we found:** `frontend/app/api/request/route.ts` is public. Nothing limits how often one visitor can post, and there is no CAPTCHA.
- **Why it matters:** Anyone can fill the enquiries table, the file folder and the staff inbox with spam.
- **Options:**
  - (a) Add a per-address rate limit.
  - (b) Add a CAPTCHA.
  - (c) Both, plus a size limit on uploads.
- **Status:** Open

### OQ-027: The frontend writes to the SQLite file directly, so it cannot live on a separate host
- **What we found:** The Next.js app opens `trade.db` itself with better-sqlite3. It writes these tables directly: `users`, `sessions`, `login_attempts`, `settings`, `enquiries`, `freight_lanes`, `origins`, `vendors`, `uploads`, `items`, `buyers`, `contacts`, `buyer_events`, `sendouts`, `sendout_messages` (and the supplier discovery schema). It also reads backend tables such as `stock_watch`, `stock_messages`, `stock_proposals`, `stock_policies` and `catalog_products`.
- **Why it matters:** The website and the backend must share one disk. We cannot put the public website on its own server. `TRADE_DEPLOYMENT_ID` (added 2026-11-29) only fixes the "same database" check, not this.
- **Options:**
  - (a) Keep one host.
  - (b) Move the console writes behind backend API calls.
  - (c) Split the public site from the console.
- **Status:** Open

### OQ-028: The inventory page shows stock that sendouts refuse
- **What we found:** The inventory page lists online items. Sendouts use `listingItems`, which also needs an active vendor, an approved stock proposal, an enabled stock policy, a real incoming vendor message, and fresh confirmed stock and price. Many items on the inventory page can never reach a sendout.
- **Why it matters:** Staff see stock they cannot offer and do not know why.
- **Options:**
  - (a) Show a "not sendable" reason on each inventory row.
  - (b) Only list sendable items by default, with a switch to show all.
- **Status:** Open

### OQ-029: Unknown buyer country has no review state
- **What we found:** Buyer discovery now looks for a country in the page data, the website domain and the page text. If none is clear, the page is excluded with the reason "Unknown geography". The lead table only allows Pending Review, Approved, Rejected and Duplicate, so there is no place to keep these leads for a person to look at.
- **Options:**
  - (a) Keep excluding them. Safe, but real leads may be lost.
  - (b) Add an "Unknown geography" status through a careful table change, so a person can check the country by hand. Approval stays blocked until the country is known.
- **Question:** Do we want a review state for these leads?
- **Status:** Open

### OQ-030: Four-eyes check on export records
- **What we found:** The person who creates a freight or sales record in Export Quotes can also approve or verify it. Nothing stops self-approval.
- **Options:**
  - (a) Block approval by the same user who created the record.
  - (b) Allow it for a single-admin team, but record it clearly in the audit.
- **Question:** Do we need a second person to approve export records? Not built yet.
- **Status:** Open

### OQ-031: Shortlist check does not tie freight and price to the shortlist
- **What we found:** `valid_shortlist` in Export Quotes checks the quantity and the supplier name. It does not check that the freight destination and product match the shortlist, or that the supplier price matches the shortlisted offer.
- **Options:**
  - (a) Also compare destination and product with the shortlist.
  - (b) Also compare the supplier unit price with the offer price and block big gaps.
- **Question:** Which of these checks must block a quote?
- **Status:** Open

### OQ-032: Duplicate check in buyer discovery slows down as data grows
- **What we found:** `duplicates()` in buyer discovery compares each new lead with every stored lead and buyer. The work grows with the square of the data.
- **Options:** Compare only rows with the same domain or a similar name key, or keep a sorted index.
- **Question:** At what size should we fix this?
- **Status:** Open. 2026-12-01: `duplicates()` now keeps SQL from sending rows whose domain and name length rule them out, and gives the same matches (`test_perf_buyer_duplicates.py`). Measured at 500 leads and 300 buyers it only took about 6 ms, so the real gain is at much larger sizes. Still open: whether we want a stored name key for buyers (needs a change to the shared `buyers` table).

### OQ-033: Buyer matching rebuilds the offer list for every job
- **What we found:** `offers()` in buyer matching is worked out again for each job, even when stock has not changed.
- **Options:** Cache the list until a stock or catalog change event arrives.
- **Question:** Is the extra speed worth the cache rules?
- **Status:** Open. 2026-12-01: the list, summary, shortlists and sync now read the offer list once per request instead of once per job (see log). A cache across requests is still not built. One read still takes about 2 seconds at 5,000 products, and Export Quotes still reads it once per sales record.

### OQ-034: RFQ upload parses files inside an async route and stores them on local disk
- **What we found:** The RFQ upload route reads and parses the file inside an async handler, which can block other requests. Original files are saved on the local disk of one server.
- **Options:** Move parsing to a worker or thread, and move file storage to shared storage when we run more than one server.
- **Question:** When do we plan more than one backend server?
- **Status:** Open

### OQ-035: Unused files in buyer_foundation
- **What we found:** `buyer_foundation/providers.py` and `interfaces.py` are not used by any agent.
- **Options:** (a) Delete them. (b) Keep them and wire the agents to them.
- **Question:** Which one do we choose?
- **Status:** Open

### OQ-036: Opt-out and decline detection still reads plain wording
- **What we found:** The stock monitor looks for words like "unsubscribe" and "cannot supply" in a supplier reply. We now strip footers and signatures first, and an opt-out never declines other requests, but a polite reply such as "please do not stop emailing us" can still look like an opt-out.
- **Options:** (a) Keep the cautious rule: a wrong opt-out only pauses outreach until an admin clears it. (b) Ask the AI to classify the intent and let an admin confirm.
- **Question:** Is a false opt-out acceptable, or do we want AI intent checks?
- **Status:** Open

### OQ-037: One monitoring cycle holds the write lock for a long time
- **What we found:** The stock monitoring cycle runs under one long write lock. With 10,000 watched items it can run about 40,000 queries in one cycle, and other writes wait.
- **Options:** Process suppliers in small batches with a commit after each, or read first and write only what changed.
- **Question:** How many watched items do we expect in the first year?
- **Status:** Open

### OQ-038: Qualification loads all market prices for every job
- **What we found:** `qualification_prices` is loaded whole for each qualification job. This is fine today but grows with every price we save.
- **Options:** Filter by product category and date in SQL, or cache per run.
- **Question:** When do we expect thousands of saved prices?
- **Status:** Open

### OQ-039: The email disclosure check can flag harmless words
- **What we found:** `mail.disclosure_check` looks for words inside the text, so a word that only contains a banned word can be flagged by mistake.
- **Options:** Match whole words only, or keep a list of allowed words.
- **Question:** Do we prefer fewer false alarms or the strictest check?
- **Status:** Open

### OQ-040: Body limit code is copied, and one file sits in the wrong module
- **What we found:** `CatalogBodyLimit` and `StockBodyLimit` do the same job in two places. `workflow_console.py` lives in `supplier_stock_monitor` but is not stock monitor code.
- **Options:** Move one shared body limit and the console workflow file into `backend/core` (or the right agent).
- **Question:** Do we do this now, or when we split the code into services?
- **Status:** Open

### OQ-041: Supplier portal sync takes the write lock every 5 seconds
- **What we found:** `sync_submissions` takes a database write lock every 5 seconds even when nothing changed.
- **Options:** Check with a read-only query first and write only when there is work, or poll less often.
- **Question:** Is a 5 second delay for new portal submissions important?
- **Status:** Open

## G. Running on several servers (review of 2026-11-29)

### OQ-042: Buyers in Pakistan are now blocked from RFQ, matching and quotes
- **What we found:** Pakistan is in the UN M49 Asia region. The "buyers outside Asia" rule now applies at RFQ linking, Ready for Matching, matching requirements, export sales records and frontend sendouts. So a local Pakistani buyer can no longer go through the trade workflow. Old records are not changed, but they show a blocker.
- **Why it matters:** This follows the written policy in `PROJECT_CONTEXT.md`. If some real buyers in `trade.db` are in Pakistan or other Asian countries, their open RFQs will now stop at review.
- **Question:** Is that intended, or should domestic (Pakistan) buyers be an allowed exception?
- **Status:** Decided 2026-12-02 → D-008

### OQ-043: Which database to move to, and when
- **What we found:** All services share one SQLite file. That works on one machine with several processes (Stage 1), but not across machines. The code has about 136 `BEGIN IMMEDIATE`, 72 `INSERT OR REPLACE/IGNORE` and 31 SQLite JSON calls to rewrite.
- **Options:** (a) PostgreSQL with one schema per service and a migration tool such as Alembic or plain numbered SQL files, done one agent at a time behind `backend/core`. (b) Stay on one machine for now and scale up the machine.
- **Question:** Do we need a second machine soon, or can Stage 1 (one bigger machine) carry the next months?
- **Status:** Decided 2026-12-02 → D-011

### OQ-044: Job leases before running two copies of a worker
- **What we found:** Job claims are now safe (`WHERE status='Queued'`). But there is no heartbeat. Startup recovery still marks every Running job of the enabled workers as failed. So only one copy of each worker container may run (see `deploy/README.md`).
- **Options:** Add `locked_by` and `heartbeat_at` to each job table, and recover only jobs with an old heartbeat.
- **Question:** Do this before Stage 1 goes live, or only when one worker copy is not enough?
- **Status:** Open

### OQ-045: Which service owns supplier onboarding and the supplier portal?
- **What we found:** `CARDBOARD_SERVICES` puts the onboarding and portal routes under `discovery`. In the three-server plan, discovery belongs to Research, but supplier self-service belongs to Storefront and Trade operations.
- **Question:** Should onboarding and portal be their own service name (for example `portal`) so they can run with the trade API?
- **Status:** Open

### OQ-046: Is the supplier login limit per email too weak or too strict?
- **What we found:** Supplier sign-in allows 8 tries per email per 15 minutes. Since 2026-12-01 the per-visitor limit works properly when `CARDBOARD_TRUST_CLIENT_IP_HEADER=1`. The per-email number was left alone on purpose.
- **Question:** Do we keep 8 per 15 minutes, or add a slow-down like the console has?
- **Status:** Open

## H. Pricing and access (acceptance run of 2026-12-01)

Details and numbers for each are in [ACCEPTANCE_REPORT_2026-12-01.md](architecture/ACCEPTANCE_REPORT_2026-12-01.md) §9.

### OQ-047: Gross margin or markup?
- **What we found:** The backend export quote uses gross margin by default (`price = cost / (1 - m)`). The frontend price list uses markup (`price = cost × (1 + m)`). At 10% on a cost of 3,814.29, that gives 4,238.10 vs 4,195.72. The backend allows only 7–12%. The frontend has no band. The Operations minimum-margin check always uses gross margin.
- **Question:** Which one is the company rule? After that, both apps should use it, and the 7–12% band should apply to both.
- **Status:** Decided 2026-12-02 → D-009

### OQ-048: Can unverified lane freight appear on buyer price lists?
- **What we found:** The frontend CFR price uses `freight_lanes.rate_40hc_usd` ("CONFIRM with forwarder") with no verified flag and no expiry. Export quotes require verified, current freight.
- **Question:** Should CFR on price lists and sendouts be hidden, marked "estimate", or allowed?
- **Status:** Decided 2026-12-02 → D-010

### OQ-049: Can sales users see supplier names and vendor costs?
- **What we found:** The inventory list hides them from sales, but match job detail shows the supplier name, the supplier price and the raw catalog data.
- **Question:** Should sales see them? This links to OQ-015.
- **Status:** Open

### OQ-050: Can sales users send sendouts without an admin review?
- **What we found:** The sendout server actions need only a signed-in user. Delivery today only writes `.eml` files.
- **Question:** Should an admin approve before a sendout leaves, once real sending exists?
- **Status:** Open

### OQ-051: Carton volume on price lists may be half the real size
- **What we found:** `frontend/lib/trade/pricing.ts:56` uses half the flat area times the board thickness for a folded RSC. A folded carton has two layers. If that assumption is wrong, CBM, freight per piece and container fit are understated by about 2×.
- **Question:** What is the intended folding assumption?
- **Status:** Open

### OQ-052: Fewer "excluded references" in the price comparison
- **What we found:** To speed it up, the market comparison no longer loads references of a different packaging type. So they don't appear in "Excluded references" any more. Matches, ranges and status are unchanged.
- **Question:** Is the shorter list acceptable?
- **Status:** Open

## I. Product completion (2026-12-02)

### OQ-053: Does an Admin's Supplier Portal review count as identity evidence for matching?
- **What we found:** A supplier went all the way through the portal. An admin approved its company, document, product and stock in the Verification Center, and the lot showed in Verified Virtual Inventory. But matching still blocked it. Matching only accepted suppliers proven by the qualification agent (Agent #2) and watched by email stock monitoring. So the two verification paths did not meet.
- **What we changed (2026-12-02, reversible):** For stock that comes through the portal only, the admin's approved company + document review counts as identity evidence. It also needs a verified account and a Pakistani facility address. Email monitoring is not required, because portal stock has its own freshness rule. The supplier must still be set to **active** by an admin, opt-out and exclusion still block, and monitored (email) stock keeps the old rules. The code is in `supplier_stock_monitor/domain.py` `eligibility(..., portal_stock=True)`.
- **Question:** Is a human portal review enough, or should portal suppliers also need an Agent #2 identity check before their stock can be quoted?
- **Status:** Decided 2026-12-02 → D-006

### OQ-054: Who can be invited to the Supplier Portal?
- **What we found:** The invitation workspace treats these as eligible: suppliers with an approved application, active suppliers, and suppliers whose onboarding was already opened.
- **Question:** Should only approved applications and verified suppliers be invited?
- **Status:** Decided 2026-12-02 → D-007

### OQ-055: Should the buyers table store a buyer segment?
- **What we found:** The console Add buyer form could offer a segment (manufacturer, e-commerce, retailer, wholesaler or distributor, 3PL or fulfilment, startup). The `buyers` table has no segment column. Only a free-text `industry` column exists.
- **What we did (2026-12-02):** Nothing. We did not add a column and did not put the segment into `industry`. The form only got the new product family list.
- **Question:** Do we add a small `segment` column to `buyers` (and to the legacy create and edit endpoints), or keep using `industry` for this?
- **Status:** Open
