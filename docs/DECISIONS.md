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

