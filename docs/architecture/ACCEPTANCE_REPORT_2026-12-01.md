# Engineering acceptance report — 2026-12-01

> **Current state, not a target.** This report covers the code in the working tree on 2026-12-01 (uncommitted, on top of commit `c96a02d`). Proposed architecture is marked **Proposed**. Every "Working" entry was exercised on a running isolated stack or by an automated test. A route or page that merely exists is not counted as working.

## 1. Executive summary

- **Verdict: not production-ready yet. Ready for a supervised single-machine pilot** once the P0 items below are done.
- The core trade loop works on the isolated QA stack: RFQ intake (form and upload), review with the outside-Asia rule, matching, and the legacy pricing export (189 rows hand-recomputed, 0 mismatches). Export quotes is the exception: it is **blocked** because its one-time database migration has never run on the live database.
- AI and search features could not be accepted end to end. QA ran with providers switched off on purpose, to avoid paid calls. They are **Blocked by Configuration**, not proven working.
- Today we fixed 1 regression introduced by the 11-29 work (country names) and 1 safety gap in the provider kill switch, plus 4 QA defects, 6 security defects, 3 pricing-traceability gaps and 3 measured performance bottlenecks. Matching list views went from about 52 s to 3.6 s on 5,000 products.
- Running on several servers still needs PostgreSQL, job leases and shared file storage. The code now supports API-only and worker-only processes on **one** machine. This was verified at runtime.

How the work ran: Opus supervised. Sonnet agents did QA, performance, commercial and security fixes, an Opus agent did the security review and the final code review, and a Haiku agent did the doc cleanup. Git worktrees were **not** used. The 206 uncommitted changes exist only in the main working folder, so a worktree (which starts from the last commit) would have shown agents old code. Each agent got explicit file ownership instead.

## 2. Functional acceptance matrix

Stack: backend on :8100 and frontend production build on :3100, against a snapshot copy of `trade.db`, with `CARDBOARD_DISABLE_PROVIDERS=1` and `STOCK_EMAIL_MODE=mock`. Evidence (scripts, screenshots, timings) was kept in the session scratchpad and is not committed.

| Area | Workflow | Status | Evidence / note |
|---|---|---|---|
| Platform | `/livez`, `/readyz`, `/health` | Working | 200 / 200 / 200, enabled workers listed |
| Platform | Worker-only process (`CARDBOARD_SERVICES=none`) | Working | readyz shows `services:[]`, agent routes return 404 |
| Platform | API-only process (`CARDBOARD_WORKERS=none`) | Working | readyz shows `workers:[]`, routes return 200 |
| Platform | Admin and sales login (UI) | Working | Both land on /console |
| Platform | 10 agent dashboards, desktop 1440 and mobile 390 | Working | All 200, 0 console errors (one mobile dashboard spot-checked visually) |
| Platform | Sales vs admin permissions | Working | Sales gets 403 on files, template, catalog, stock, discovery, qualification, operations and export proxies. Anonymous gets 401. |
| Platform | Frontend production build | Working | Exit 0 (re-run on final code, see §12) |
| Platform | Scheduler execution (discovery, buyer discovery) | Blocked by Configuration | Needs search provider. Not run. |
| Platform | Job recovery and duplicate-claim safety | Working (tests) | Claim-once tests for discovery and qualification, recovery switch tests |
| Supplier | Supplier list and eligibility reasons | Working | `/console/vendors`, eligibility reasons returned |
| Supplier | Qualification evaluate (AI) | Blocked by Configuration | Review screen loads. Evaluate needs Gemini. |
| Supplier | Public supplier application | Working | Validation error path and accepted reference |
| Supplier | Supplier portal invite and login | Blocked by Configuration | 503 "Supplier portal migration is required" on the DB copy |
| Supplier | Catalog upload, review, publish (no AI) | Working | XLSX gives 2 rows. Bad row rejected 409, good row published. |
| Supplier | Stock monitor overview | Working | 200 |
| Supplier | Stock request and mock drafts | Partially Working | Blocked by data: no verified, monitored supplier in the DB |
| Supplier | Opt-out / do-not-contact safeguard | Working | 409 at eligibility. Draft-send suppression covered by tests. |
| Buyer | Buyer discovery dashboard (no live run) | Working (read-only) | Live run needs search |
| Buyer | Buyer intent analyze | Blocked by Configuration | Needs AI. Dashboard loads. |
| Buyer | RFQ via website form | Working | `/api/request` 200. Attachment now auto-extracted (fixed today). |
| Buyer | RFQ via upload | Working | 2 lines parsed. Size column now parsed (fixed today). |
| Buyer | RFQ review to Ready for Matching | Working | Asian buyer 422. Linked buyer now required (fixed today). |
| Buyer | Buyer geography | Working after fix | Netherlands and UK were rejected as "unknown". Fixed, with 59 alias test cases. |
| Buyer | Matching against verified inventory | Working (as designed) | Job completes. 0 matches because the DB has no verified inventory. |
| Buyer | Alternative sourcing when no stock | Not Implemented | No alternative-sourcing path exists |
| Buyer | Email RFQ intake | Not tested | Needs inbound mail. Not exercised. |
| Commercial | Legacy pricing export (EXW/FOB/CFR) | Working | 189 × 5 prices hand-recomputed, 0 mismatches |
| Commercial | Ops pricing guard | Partially Working | Correctly blocks `UNVERIFIED_INVENTORY`. Margin maths not reachable without verified stock. |
| Commercial | Export quote creation and approval | Broken on live DB / Working in tests | 503 until `export_quotes/migration.py` runs. 48 tests pass. |
| Commercial | Verified freight gate | Working (tests) | Unverified or expired freight blocks approval. Freight expiring before shipment now blocks too (today). |
| Commercial | 7–12% margin band | Working (backend) / Not enforced (frontend) | Backend 422 outside 7–12. Frontend has no band (owner decision D-3). |
| Commercial | Competitor price comparison | Working (tests) | Reference only, not a landed price |

## 3. Confirmed defects fixed today

| # | Defect | Fix | Proof |
|---|---|---|---|
| F1 | **Provider kill switch did not work.** A blank env var fell back to the real key in `backend/.env`. | Blank env var now overrides. New `CARDBOARD_DISABLE_PROVIDERS=1` blanks all `*API_KEY*` names. | Unit tests, plus runtime: all Gemini workloads and search show `configured:false` |
| F2 | Common country names rejected as unknown (11-29 regression), blocking UK and Netherlands buyers | `country_aliases.json`, alpha-3 codes, accent folding. Frontend table checked by a drift test. | 59 parametrized cases |
| F3 | RFQ could reach matching with no buyer | 422 "Link an eligible buyer before matching" | Test |
| F4 | RFQ "Size" column ignored | Parses L×W×H with unit | Test |
| F5 | Enquiry attachments not extracted | `auto_extract_enquiry` with path and size guards | Test |
| F6 | Sales saw an admin-only attachment link | Link hidden for sales | tsc and lint only. Not browser-verified. |
| F7 | Login lockout bypassed by a fake `X-Forwarded-For` | Header trusted only with `TRUSTED_PROXY_HOPS`, plus a per-email slow-down with no hard lock | Tests, tsc |
| F8 | Login timing revealed which emails exist | Dummy scrypt check | Code review |
| F9 | Console session tokens stored in plain text | sha256 stored and compared. One shared `core/auth.py`. | Tests |
| F10 | Supplier portal and onboarding rate limits were effectively global | Trusted client-IP header, plus a per-IP limit on applications | Tests |
| F11 | A bounce or complaint on a draft email did not suppress the address | Joined through `email_send_attempts` | Test |
| F12 | Double submit sent a sendout twice | Per-message claim | tsc and lint. Not run live. |
| F13 | Freight valid today but expiring before shipment | Approval blocker | Test |
| F14 | CIF/CIP without insurance, DDP without duties | Approval blockers | Test |
| F15 | Approved quote did not record its pricing policy | `approval.pricing_policy_id` and `minimum_margin` stored | Test |

## 4. Performance benchmark

Synthetic DB (the real one has only 827 rows): 200 suppliers, 5,000 catalog products with fresh stock, 500 leads, 300 buyers, 300 match jobs and 2,000 prices. Script: `backend/tests/bench_perf.py` (`build <dir>`, then `run <dir>`). Rows marked * are a single run.

| Operation | Before | After | Change |
|---|---|---|---|
| Matching `/jobs` list (12 jobs) | 51.7 s, 960k SQL | 3.6 s, 56k SQL | 14× |
| Matching summary* | 90.3 s, 1.40M SQL | 3.3 s, 58k SQL | 27× |
| Matching shortlists* | 36.5 s | 4.2 s | 9× |
| Matching synchronize* | 35.8 s | 3.2 s | 11× |
| Export-quotes sales list, 100 records* | 251 s, 5.6M SQL | about 3.2 s (`shared_inventory`) | about 78× |
| Market price compare | 62 / 90 ms (p50/p95) | 17 / 32 ms | 3.6× |
| Qualification price step | 81 / 172 ms | 23 / 54 ms | 3.5× |
| Buyer duplicate check at 20k leads | 407 ms | 295 ms | 1.4× (still O(N), OQ-032) |
| Stock cycle at 2,000 watches | 650 ms, 12.5k SQL in one write lock | unchanged | Measured only (OQ-037) |

Remaining hot spot: one inventory read costs about 3.5 s at 5,000 products (about 16 SQL per product, mostly in `supplier_stock_monitor.domain`). A cross-request cache is OQ-033.

QA timings on the real-sized copy (20 calls, p50/p95 ms): all main GET endpoints are under 60/60, except buyer-discovery/summary at 161/233 and discovery/summary at 99/134.

Not measured: CPU and memory under load, Crawlee or browser resources, LLM token use and latency (providers off), frontend bundle size.

## 5. Security and scalability findings (open)

| Sev | Finding | Status |
|---|---|---|
| Medium | Sales can read vendor names and cost prices in match job detail | Owner decision D-5 |
| Medium | Sales can send sendouts with no admin review | Owner decision D-6 |
| Medium | Public enquiry form has no rate limit or CAPTCHA (OQ-026) | Open |
| Medium | Frontend FX setting silently falls back to 280 | Open |
| Low | `/health` shows the PID and deployment fingerprint without auth | Open |
| Scale | One SQLite file, about 136 `BEGIN IMMEDIATE` and 72 `INSERT OR …` | Stage 2 (OQ-043) |
| Scale | No job heartbeat: only one copy of each worker may run | Stage 1 (OQ-044) |
| Scale | Files on local disk. Frontend writes 15+ tables directly. | Stage 2 and 3 (OQ-027) |

## 6. As-built architecture (2026-12-01)

```mermaid
flowchart LR
  B[Browser] --> FE[Next.js :3000<br/>website + console]
  FE -->|proxy via backend-proxy.ts<br/>BACKEND_URL_*| API
  FE -->|direct writes: users, sessions,<br/>enquiries, uploads, sendouts...| DB[(SQLite trade.db<br/>one file)]
  subgraph Backend one codebase, roles by env
    API[FastAPI API<br/>CARDBOARD_SERVICES]
    W[Workers in-process<br/>CARDBOARD_WORKERS]
    CORE[backend/core<br/>db, auth, settings, services, migrate]
  end
  API --> CORE --> DB
  W --> CORE
  W -->|keys off when<br/>CARDBOARD_DISABLE_PROVIDERS=1| P[Gemini, SerpApi, Resend]
  FE --- FS[(local files: uploads,<br/>outbox, attachments)]
  API --- FS
```

## 7. Target distributed architecture (**Proposed**)

```mermaid
flowchart LR
  U[Buyers and suppliers] --> S1[Server 1 Storefront<br/>Next.js, no DB access]
  A[Admin and sales] --> S1
  S1 -->|authenticated API| S3[Server 3 Trade Ops<br/>FastAPI + workers]
  S3 -->|research jobs| Q[(Job tables with leases<br/>later a queue)]
  Q --> S2[Server 2 Research<br/>discovery, crawl, extraction]
  S2 -->|evidence events| Q
  S3 --> PG[(PostgreSQL<br/>schema per service)]
  S2 --> PG
  S3 --> OBJ[(Object storage)]
  S2 --> OBJ
  S3 --> E[Email, Gemini]
  S2 --> W[Approved sources]
```

Order of the move, and why: leases first (cheap, unlocks two worker copies), then PostgreSQL (the only way to get a second machine), then storefront writes behind APIs. Redis, Rust, Kubernetes and an external queue are **not justified yet**. Measured load is tiny, and job tables with leases cover the next step. Revisit with real traffic numbers.

## 8. Remaining blockers

- **Technical:**
  - The export-quotes migration has not run on the live DB.
  - The supplier portal migration is missing on the copy; check the live DB.
  - There is no verified inventory, so matching, the pricing guard and quotes can't be exercised end to end on real data.
  - The AI and search paths are unaccepted.
- **Commercial:** see §9. The markup vs margin choice and the freight verification policy decide whether quotes are correct.

## 9. Decisions needed from the owner

| # | Decision | Current behaviour |
|---|---|---|
| D-1 | Pakistani and other Asian (including Gulf) buyers (OQ-042) | Blocked everywhere. 10 of the 30 live buyers are in Gulf or Asian countries. |
| D-2 | Gross margin vs markup | Backend default is gross margin (`cost/(1-m)`). Frontend uses markup (`cost×(1+m)`). At 10% on 3,814.29 that gives 4,238.10 vs 4,195.72. |
| D-3 | The 7–12% band in the frontend, and the minimum-margin basis | Backend only. The minimum check uses gross margin even for markup quotes. |
| D-4 | Unverified lane freight on buyer price lists (frontend CFR) | Shown with no verified or expiry gate |
| D-5 | Sales access to vendor names and costs | Visible in match job detail |
| D-6 | Sales sending sendouts without admin review | Allowed |
| D-7 | Prospect buyers in sendouts (OQ-025) | Allowed |
| D-8 | Export quote self-approval (OQ-030) | Allowed |
| D-9 | Supplier login per-email hard lock vs slow-down (OQ-046) | Hard lock after 8 |
| D-10 | Carton volume assumption in `pricing.ts:56` (folded RSC uses half the flat area) | May understate CBM about 2×. Please confirm. |
| D-11 | Smaller "excluded references" list in the price comparison (other packaging types no longer listed) | Changed today. Matches unchanged. |
| D-12 | Run the export-quotes migration on the live DB (after backup) | Not run |

Open-question numbers: D-1 = OQ-042, D-2/D-3 = OQ-047, D-4 = OQ-048, D-5 = OQ-049, D-6 = OQ-050, D-7 = OQ-025, D-8 = OQ-030, D-9 = OQ-046, D-10 = OQ-051, D-11 = OQ-052.

Fixed after the final review (2026-12-01):
- The per-visitor application limit is skipped without a trusted address, so it can't become one limit for the whole site.
- The hard login lock applies only to a trusted address.
- `CARDBOARD_DISABLE_PROVIDERS` now also blanks the Resend key.
- "turkey", "emirates", "georgia", "jordan", "chad" and "guinea" are no longer guessed as countries from page text.

Still open from that review:
- One bounce suppresses all co-recipients of a draft, because delivery events have no recipient field.
- Manual QA scripts still use raw session tokens.
- `/market/prices` returns at most 5,000 rows by default.
- A crash mid-send holds the sendout claim for 10 minutes.
- `buyer_foundation/providers.py` (unused) still reads keys directly.

## 10. Prioritized roadmap

| P | Task | Depends on | Why / impact |
|---|---|---|---|
| P0 | Decide D-2, D-3 and D-4, then align frontend and backend pricing | Owner | Quotes may be wrong otherwise |
| P0 | Run the export-quotes migration (D-12) with a verified backup | Owner approval | Export quotes unusable today |
| P0 | Restart frontend and backend together on the new code | — | Live :8000 runs old code (no `/livez`). Hashed sessions need both sides. |
| P0 | Put real verified inventory through catalog and stock, then re-run acceptance on matching, pricing guard and quotes | Data | The core loop is unproven on real data |
| P1 | Supervised AI and search acceptance with small budgets | Owner OK for spend | 6 workflows are Blocked by Configuration |
| P1 | Job leases and heartbeats (OQ-044) | — | Lets two worker copies and rolling restarts run safely |
| P1 | Rate limit and CAPTCHA on the public enquiry form (OQ-026) | Trusted proxy setup | Spam and disk risk |
| P1 | Decide D-5, D-6, D-7 and D-8, then enforce them | Owner | Commercial data exposure |
| P2 | Inventory read cache (OQ-033). Shorter stock-cycle lock (OQ-037). | — | 3.5 s per read at 5k products |
| P2 | Move the admin check, Gemini gateway, `enforce_action` and geography into `backend/core` (OQ-001) | — | Removes most cross-agent imports |
| P2 | Try `deploy/compose.single-host.yml` on a Docker host | Docker host | Container files are untested |
| P3 | PostgreSQL (OQ-043), object storage, storefront behind APIs (OQ-027) | P1 done, real load data | Needed only for a second machine |

## 11. Production readiness

| Gate | Result |
|---|---|
| Backend regression | See §12 |
| Frontend tsc and lint | Pass |
| Frontend production build | See §12 |
| Browser acceptance (dashboards, roles, mobile) | Pass on the isolated stack |
| End-to-end trade loop on real verified data | **Not met** |
| AI and search acceptance | **Not met** (providers intentionally off) |
| Docker / single-host deployment | **Not run** (no Docker on this machine) |
| Pricing policy decisions | **Not met** (D-2 to D-4) |

**Assessment:** suitable for a supervised single-machine pilot after the P0 items. Not production-ready.

## 12. Final verification and data preservation

Run by the supervisor after every agent had finished and all changes were merged:

| Check | Result |
|---|---|
| Backend `pytest tests -q` (offline, temp data folder) | **627 passed, 0 failed** (baseline this morning: 507 passed) |
| Same suite with `CARDBOARD_DISABLE_PROVIDERS=1` | 19 discovery tests fail, as expected: they inject fake keys behind mocked HTTP, and the flag blanks them. This shows the switch works. Normal runs don't set it. |
| Frontend `npx tsc --noEmit` | Pass |
| Frontend `npm run lint` | Pass |
| Frontend `npm run build` (separate `.next-qa` folder) | Pass, exit 0 |
| Provider kill switch at runtime | All Gemini workloads `configured:false`, search `configured:false` |
| Docker build | Not run (Docker not installed) |
| Browser acceptance after the final small fixes (F6, the lockout change) | Not re-run. tsc, lint and build only. |

**Data preservation** (live `frontend/data/trade.db`, opened read-only):
- `PRAGMA integrity_check` is ok, with 0 foreign-key violations.
- 102 tables and 827 rows this morning, 102 tables and 827 rows at the end, with **no table differences**.
- All 9 `.bak` backups are present.
- QA used only a snapshot copy in the session scratchpad. That copy contains business data, including one real email address, so delete it when you no longer need it.
- The live app on :3000 and :8000 was never stopped or changed.
- No email was sent, no paid provider was called, and nothing was committed.
- The code graph report contains no email addresses.
