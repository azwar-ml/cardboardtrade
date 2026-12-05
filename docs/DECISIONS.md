# Decisions

These are the decisions we have made, written in plain English. Each one says what we chose, why, and which open question it closed. Use this file to check later whether the system still matches what we agreed.

**How to add one:** give it the next `D-0xx` number, newest at the bottom. Link the open question it answers, then mark that question as "Decided" in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md). Don't delete old decisions. If we change our mind, add a new decision that says it replaces the old one.

---

### D-001 — Module docs live next to the code
- **Date:** 2026-11-25
- **What we decided:** Every module keeps a `README.md` (the overview) and a `context/` folder (one file per feature, with the details) inside its own code folder, for example `backend/agents/buyer_rfq/README.md`.
- **Why:** When you edit a module, its docs are right there. That makes them easy to find and easy to keep up to date.
- **Closes:** setup request (no open question).

### D-002 — One log file per day
- **Date:** 2026-11-25
- **What we decided:** Daily work is written to `docs/log/YYYY-MM-DD.md`, using the shape in `docs/log/_TEMPLATE.md`.
- **Why:** Small files are quick to read. A new session only needs to read the last few days instead of one huge file.
- **Closes:** setup request.

### D-003 — First cleanup pass is docs and tidying only, no code changes
- **Date:** 2026-11-25
- **What we decided:**
  - Old result and report files moved from the repo root to `docs/archive/root-results/`.
  - Old guides moved to `docs/guides/`, and the original buyer build prompt moved to `docs/archive/specs/`.
  - `.gitignore` cleaned up.
  - Code was not restructured. Ideas for restructuring are kept as open questions.
- **Why:** There were uncommitted code changes in progress. Moving code at the same time would be risky.
- **Closes:** setup request.

### D-004 — Subagents run on Sonnet at medium effort
- **Date:** 2026-11-25
- **What we decided:** Two project subagents live in `.claude/agents/`:
  - `explorer` is read-only and gathers context.
  - `executor` makes the planned changes.
  - Both use `model: sonnet` and `effort: medium`.
  - The main session gives them the work, so it doesn't fill up with raw file contents.
- **Why:** It is cheaper and faster, and it keeps the main session's context clean.
- **Closes:** setup request.

### D-005 — One curated knowledge base for coding assistants
- **Date:** 2026-11-29
- **What we decided:** `PROJECT_CONTEXT.md` is the shared, versioned project context for Codex, Claude, Antigravity, and human contributors. `AGENTS.md`, `CLAUDE.md`, and `.agents/rules/project-context.md` point to it and keep only tool-specific guidance. Record verified facts and accepted decisions, not full chat transcripts.
- **Why:** Separate chats do not share memory automatically. One checked-in source reduces conflicting claims about current code, demo behavior, and proposed design.
- **Closes:** user request for cross-assistant project context (no open question).

### D-006 — An admin's portal review counts as identity evidence, but email alone never does
- **Date:** 2026-12-02
- **What we decided:** Stock that comes through the Supplier Portal can be matched and quoted without an Agent #2 identity check, but only if an admin has approved **both** the company review and the document review. The supplier also needs a verified email, a Pakistani facility address, and **active** status set by an admin. A verified email is required but is never enough by itself. Company, product and stock approvals stay three separate admin decisions. Email-monitored stock keeps the old rules.
- **Why:** The owner approved the direction, provided a person independently checks the supplier's identity and documents.
- **Where:** `supplier_stock_monitor/domain.py` `eligibility(..., portal_stock=True)`, `supplier_discovery/portal.py` `eligible_stock`.
- **Closes:** OQ-053.

### D-007 — Only admin-approved Pakistani suppliers can be invited to the portal
- **Date:** 2026-12-02
- **What we decided:** A supplier can be invited only if an admin approved it, either through an approved application or by setting the supplier to active, **and** there is evidence it is in Pakistan: an approved application (the form only accepts Pakistan), a linked discovery lead, or a supplier country. A blank country is not evidence. Any non-Pakistan country blocks the invitation. "Onboarding already opened" no longer counts.
- **Why:** The owner's instruction for OQ-054.
- **Where:** `supplier_discovery/portal.py` `invite_blockers`, used by both invite endpoints and by the preview and eligible list in `workspace.py`.
- **Closes:** OQ-054.

### D-008 — Markets: verified Pakistani suppliers, buyers in the Gulf, USA and EU
- **Date:** 2026-12-02 (owner confirmation)
- **What we decided:** We buy only from verified Pakistani suppliers. We sell to buyers in the six Gulf (GCC) countries (Saudi Arabia, UAE, Qatar, Kuwait, Bahrain, Oman), the USA and the 27 EU countries. Every other country, including Pakistan, the UK and the rest of Asia, is outside the target market. Unknown countries are never eligible.
- **Why:** The old rule was "outside UN M49 Asia". The Gulf countries are in Western Asia, so that rule wrongly blocked them.
- **Where:** `buyer_discovery/geography.py` `buyer_market` and `frontend/lib/trade/geography.ts` `buyerMarket` (the same lists, `GULF`, `EU`, `US`). Every buyer gate uses these two functions: discovery, RFQ linking, matching delivery places, export quote destinations, sendouts and the console labels. Supplier side: `supplier_stock_monitor/domain.py` `eligibility` (Pakistan evidence) and D-007 (invitations).
- **Closes:** OQ-042.

### D-009 — Pricing: 7–12% gross margin after all door-to-door costs
- **Date:** 2026-12-02 (owner confirmation)
- **What we decided:** Price = total delivered cost ÷ (1 − m), with m between 7 and 12 percent. The cost includes product, inland transport, export clearance, freight, insurance, destination customs, duties and final delivery. The backend and the frontend use the same rule. The old `profit_method` / `profit_band_*` settings are ignored and cannot be changed in the app. An Operations pricing policy can raise the minimum inside 7–12%, but can never move it outside. A margin outside the band always blocks. The frontend's per-piece minimum can no longer push a price above 12%.
- **Why:** Owner decision. It also removes the old mismatch: the website used markup and the backend used gross margin.
- **Where:** `backend/core/profit_policy.py` (`read`, `effective_minimum`), `operations/pricing.py` `band_findings`, `operations/api.py` (policy publish check), `export_quotes/api.py`, `frontend/lib/trade/pricing-math.ts` (`BAND_MIN`, `BAND_MAX`, `bandedMargin`, `applyProfit`), and the read-only `ProfitPolicyForm`.
- **Data note:** The live Operations pricing policy (versions 1–2) has a minimum of 12.1%. That is outside the band, so sales quotes show a blocker until an admin publishes a corrected pricing policy, with a minimum between 7 and 12%.
- **Closes:** OQ-047.

### D-010 — Door-to-door delivery with verified logistics costs
- **Date:** 2026-12-02 (owner confirmation)
- **What we decided:** A sales quote can be approved only on a delivered term (DAP, DPU or DDP). The admin-verified logistics quote, from an approved provider, must itself include the final delivery to the buyer. On DDP it must also include destination customs clearance and import duties and taxes. A manual line in the draft is not verified evidence. A draft can still be saved with blockers. Console price lists (FOB, CFR) stay indicative: they are labelled as estimates that exclude destination customs and delivery, and they are never binding.
- **Why:** Owner decision. A binding price must never rest on unverified freight or customs costs.
- **Where:** `export_quotes/api.py` `door_to_door_blockers` (in `sales_blockers`), and the CFR notes in `frontend/lib/trade/pricing-math.ts`.
- **Closes:** OQ-048.

### D-011 — PostgreSQL is the target database; finish locally first, then three servers
- **Date:** 2026-12-02 (owner confirmation)
- **What we decided:** PostgreSQL replaces SQLite before a second machine is used (Stage 2 in `MICROSERVICES_READINESS.md`). The whole product is completed and validated locally first, on the shared SQLite file. Hosting then follows the existing three-server plan (`THREE_SERVER_GROWTH_PLAN.md`). No PostgreSQL code is written in this product-completion phase.
- **Why:** Owner decision. It keeps the current work focused on a working product.
- **Closes:** OQ-043.

### D-012 — Admin approvals stay as they are
- **Date:** 2026-12-02 (owner confirmation)
- **What we decided:** Every existing admin approval stays in place:
  - final sales quotes (`export_quotes` review, admin only, with every blocker cleared);
  - shortlist, requirement, catalog and inventory approvals;
  - supplier company, document, product and stock reviews (D-006);
  - invitations (D-007);
  - protected actions in the Operations compliance policy;
  - pricing exceptions.

  Every final deal needs an admin decision, whatever its size, so large orders are covered without a separate threshold.
- **Why:** Owner instruction.


### D-013 — Trade Ops serves supplier accounts and onboarding
- **Date:** 2026-12-03
- **Decision:** Trade Ops mounts the existing supplier onboarding and portal routers through the `supplier_portal` service selector. Discovery can run independently. Using a dedicated selector lets restricted role configurations opt in to the supplier endpoints.
- **Scope:** Same host, with existing API prefixes, auth rules, database schema and file paths. The portal still uses shared helpers in the Discovery package.
- **Closes:** OQ-045.

### D-014 — CardboardTrade sells to buyers and handles suppliers manually
- **Date:** 2026-12-03
- **Decision:** CardboardTrade buys from Pakistani manufacturers and sells to overseas buyers in its own name. Trade Ops handles supplier onboarding, purchase orders and coordination manually for the initial operating phase.
- **Scope:** Supplier-facing automation is optional in this phase. Existing admin approval rules apply. Factory and origin information is disclosed where a customs, banking or product rule requires it. This decision does not authorize a B2C launch or a new import lane.
- **Reference:** [Export document checklist](guides/EXPORT_DOCUMENT_CHECKLIST.md).

### D-015 — Manual supplier onboarding document checklist
- **Date:** 2026-12-03
- **Decision:** Trade Ops asks every new supplier portal account for registration, tax registration, signatory authority, a Pakistani manufacturing facility, at least two years of operating history, and business bank evidence. Certificates, product specifications and an agreement are optional at this stage. Staff may require an agreement before purchase.
- **Scope:** The supplier submits the checklist. An Admin manually checks evidence and approves the company before sharing a meeting link. The two-year requirement is an internal onboarding rule. Accounts registered before this change can adopt the checklist by submitting it. Manager RBAC is future work.

### D-016 — Admin selects verified stock for the buyer catalog
- **Date:** 2026-12-03
- **Decision:** Supplier catalogs and stock revisions are internal submissions. A separate Admin action selects an exact approved ready-stock lot for the website. The public catalog displays an Admin-written product name, reference and approved physical specifications. Pricing, availability and terms are handled through the existing buyer enquiry and quote workflow.
- **Scope:** New listings start hidden. Staff can hide a published lot. Withdrawn, outdated, unapproved or otherwise ineligible stock drops out of the public catalog. An approval of a replacement version does not publish that version automatically. Factory identity and costs remain internal.

### D-017 — Console role and cost permissions
- **Date:** 2026-12-03
- **Decision:** Super Admin manages console accounts, reviewer assignments, buyer catalog publication and final quote approvals. Supplier Manager reviews the current company, document, product and stock revisions. Sales works on buyer enquiries, matching and sendouts with technical inventory views. Finance reads and exports supplier costs. Super Admin and Finance have internal supplier cost access.
- **Scope:** Existing `admin` accounts retain Super Admin permissions. Supplier and buyer access uses the existing separate portal and public catalog routes. Approval policies, audit and stock eligibility checks continue to apply. Storefront verification is staging-only.


### D-018 — Local SQLite and deployed PostgreSQL and Cloudinary
- **Date:** 2026-12-03
- **Decision:** Use SQLite and local files for the current Linux system and rehearsal. On deployment, run PostgreSQL on one of the three servers and store documents in Cloudinary.
- **Scope:** The host assignment remains open. Measure database round trips for portal review, matching and quote approval before choosing placement. The deployment design calls for private document delivery with application authorization, a versioned file identifier and content hash in PostgreSQL, and restore verification across both stores.
- **Status:** Local SQLite is implemented. PostgreSQL and Cloudinary are deployment decisions pending implementation and staging verification.

### D-019 — Store-first rollout with research opt-in
- **Date:** 2026-12-04
- **Decision:** Ship the storefront, supplier portal and staff-led RFQ workflow first. Run supplier and buyer research in a separate opt-in process profile. Keep research inactive during store staging.
- **Scope:** The existing store takes requests for quotations. Trade staff approve delivered offers under D-009 and D-010. The profiles retain the same-host SQLite deployment. Cross-host storage and process deployment remain governed by D-018.

### D-020 — One supervised export quote and product margin controls
- **Date:** 2026-12-04
- **Decision:** Use an initial 9% minimum for the supervised pilot. Keep gross margin and the 7–12% owner band from D-009. Supplier Managers and Super Admins can set a separate floor for each published catalog product within that band.
- **Scope:** In pilot mode, Super Admin selects one exact pending export draft after verified freight, written originals and the margin checks are in place. Other drafts and the general Operations quote authorization path stay blocked. The pilot does not dispatch a quote or open the website publicly.
- **Status:** Implemented in code. Pilot business documents and supervision are pending.

### D-021 — Bind freight to the approved requirement and permit a pre-approval pilot replacement
- **Date:** 2026-12-04
- **Decision:** The freight country and final delivery point must match the approved buyer requirement. Save, designation and approval use the same validation. A Super Admin can replace a rejected designated draft before the pilot has approved any quote.
- **Scope:** A replacement must independently satisfy the pilot's evidence, margin and shortlist checks. Both draft histories record the replacement. Approval history remains authoritative even if an approved quote is later rejected.

### D-022 — Match the Incoterm named place, product and supplier price to reviewed evidence

- **Date:** 2026-12-04
- **Decision:** For DAP, DPU and DDP, the Incoterm named place and freight delivery location must both match the buyer's approved delivery point and country. The freight product must match every selected catalog offer. The draft's single supplier price and currency must match the verified per-piece price on every selected allocation.
- **Scope:** Save, pilot designation and approval use these checks. Changed supplier prices go through the existing inventory review and shortlist approval workflow before a new draft. The operator still compares typed quote fields with the written originals during review. Existing records and audit histories are preserved.

### D-023 — Supplier Managers onboard and publish for assigned suppliers

- **Date:** 2026-12-05
- **Decision:** A Supplier Manager can record verified Pakistani facility evidence, create a supplier and issue or revoke its one-time account invitation. A Manager can activate an assigned supplier after its current portal checklist is approved and publish or hide only eligible lots for their assigned suppliers. Super Admin can manage any supplier and retains final quote approval.
- **Scope:** The existing vendor account-manager assignment governs the new actions. Buyer publication remains tied to the approved stock revision. Managers use the cost-redacted Verification Center. The public enquiry form can collect leads, and account setup requires an invitation. Retaining the form during this phase is reversible.

### D-024 — Buyer accounts and quote carts feed RFQ Triage

- **Date:** 2026-12-05
- **Decision:** Buyers use a separate account and session to save published catalog stock or a custom box specification. Custom dimensions use millimetres for the 3D preview and the RFQ. A submitted cart becomes one RFQ for staff review with the buyer's written message and contact preference.
- **Scope:** A buyer account never automatically claims an existing business buyer record. Staff verify identity and link the buyer before matching. Listing eligibility is rechecked at submission. The cart neither reserves stock nor collects payment. A call or meeting selection is a request for staff follow-up. Buyer conversations, appointment confirmation, verified account recovery and buyer-facing approved quotes are later work.

### D-025 — Private buyer conversations, appointments and quote publication

- **Date:** 2026-12-05
- **Decision:** Each buyer RFQ has a private conversation shared with its buyer account, Super Admin and one explicitly assigned staff member. Super Admin can assign Sales or Supplier Managers. A buyer can propose a call or meeting time. Assigned staff can confirm, reschedule or cancel it. Times are displayed in UTC.
- **Quote boundary:** Super Admin must explicitly publish a current, approved export quotation sourced from the same RFQ. The buyer sees the reviewed product, quantity, delivered terms, price and validity. The supervised quote pilot stays internal. A response is recorded for staff follow-up, without creating an order or sending an external message. Acceptance rechecks eligibility and expiry.
- **Matching boundary:** Supplier Managers can run deterministic matching and prepare shortlists only for RFQs assigned to them in Buyer Conversations. The RFQ must already be linked to a verified buyer and approved for matching. Supplier cost fields remain restricted, and Super Admin approves the shortlist and quote.
- **Product lines:** Each reviewed RFQ line has an independent current quotation and response. An accepted line keeps its quotation. Publishing a revision of another line preserves the rest of the request and the audit history.

### D-026 — Bound public enquiry intake on the same host

- **Date:** 2026-12-05
- **Decision:** Keep the current public enquiry format and use SQLite counters in 15-minute windows. Allow 60 attempts across the endpoint and six per trusted visitor. Apply the shared limit even when visitor identity is unavailable. Reuse the existing trusted-proxy setting. Include a retry interval when declining excess requests.
- **Scope:** Limit incoming form data to 81 MiB, including multipart overhead for up to eight 10 MiB attachments. Validate all attachments before writing any. A failed save rolls back the records and cleans up files written by that request. The Next.js bootstrap creates the additive counter table. Public launch stays on hold.
