# Buyer Matching

> Finds supplier stock that fits a buyer's request and saves it as an internal sourcing proposal for people to review.
> Last verified against code: 2026-12-04

## What it does
Staff pick an approved buyer request (from an RFQ, a buyer-intent review, an enquiry, or typed in by an admin). The module checks every published supplier offer against hard rules such as material, GSM, size, quantity, delivery date and budget. It ranks the offers that pass and lets a reviewer build a "sourcing proposal". A proposal is only an internal note. It does not reserve stock, quote a price or send any message.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes and the review rules for requirements, candidates and shortlists |
| `requirements.py` | Reads requests from RFQ, intent and enquiry sources and saves them as versioned requirements |
| `normalization.py` | Turns units, sizes and material names into one standard form |
| `inventory.py` | Builds the list of supplier offers and decides which are trustworthy |
| `engine.py` | Checks hard rules, scores, ranks and splits quantity across offers |
| `ai.py` | Optional Gemini wording help. It cannot change any result |
| `service.py` | Match jobs: queue, run, retry, restart recovery, and marking old results stale |
| `models.py` | Input and settings shapes (strict validation) |
| `sourcing.py` | Alternative sourcing requests when matching finds no verified offer |
| `storage.py` | Database setup, audit log and event helpers |
| `schema.sql` | Table and trigger definitions |

Inventory reads batch current publication evidence, stock watches and confirmations, and pending stock work. The stock monitor and inventory use the same availability rules. Each inventory read evaluates current records so that a new proposal or confirmation can affect the next read and its inventory version. A portal-only database can match approved linked stock without the Stock Monitor tables. Other offers still require stock evidence.

## API routes
Prefix: `/api/v1/buyer-matching`. Guard: `user` (any signed-in admin or sales user, from `buyer_intent.api`). Some routes need more, shown below.
| Method + path | Purpose |
|---|---|
| GET `/summary` | Dashboard counts |
| GET `/sources` | Importable RFQs, intents and enquiries, plus buyers the user can see |
| POST `/requirements/import` | Import a source as requirements (reviewer) |
| POST `/requirements/manual` | Type in a requirement (admin) |
| GET `/requirements` | List requirements (20 per page, search) |
| POST `/requirements/{id}/review` | Approve or reject a requirement (admin) |
| POST `/run` | Queue match jobs for approved requirements (reviewer) |
| GET `/jobs`, GET `/jobs/{id}` | List jobs, or one job with its candidates and decisions |
| POST `/jobs/{id}/retry` | Retry a failed job (reviewer) |
| GET `/inventory` | Inventory status; offer details only for admins |
| POST `/candidates/{id}/review` | Reject a candidate or ask for stock reconfirmation (reviewer) |
| POST `/jobs/{id}/clarification` | Record that the job needs clarification (reviewer) |
| POST `/shortlists` | Save a sourcing proposal (reviewer) |
| GET `/shortlists` | List proposals |
| POST `/shortlists/{id}/review` | Approve or reject a proposal (admin) |
| GET `/sourcing`, GET `/sourcing/gaps`, GET `/sourcing/{id}` | List sourcing requests; requirements with a gap; one request in full |
| POST `/sourcing` | Create a sourcing request from a requirement with a gap (admin) |
| POST `/sourcing/{id}/queue-research` | Record the supplier search to run. Runs nothing (admin) |
| GET `/sourcing/{id}/leads`, POST `/sourcing/{id}/candidates` | Search discovery leads, link one for review (admin to link) |
| POST `/sourcing/{id}/status` | Move the request (admin) |
| POST `/sourcing/{id}/rematch` | Queue matching again after offers are verified (admin) |
| GET `/activity` | Audit entries for this module |
| GET `/settings`, POST `/settings` | Read settings; save settings (admin) |

## Background work
- A worker loop `service.worker` wakes every 5 seconds. It marks old results stale and runs the next queued job.
- On startup `service.recover` marks jobs that were still running as Failed ("Backend restarted; explicit retry required").
- `backend/main.py` calls `migrate_buyer_matching()` and `recover_buyer_matching()`, then starts the worker task `buyer-matching-worker`. The health output reports whether that worker is running.

## Data it owns
Defined in `schema.sql`, created by `storage.migrate()`:
`buyer_match_settings`, `buyer_match_requirements`, `buyer_match_requirement_reviews`, `buyer_match_jobs`, `buyer_match_candidates`, `buyer_match_shortlists`, `buyer_match_decisions`, `buyer_match_invalidations`, `buyer_match_events`, `buyer_sourcing_requests`, `buyer_sourcing_candidates`, `buyer_sourcing_events`.
Many database triggers protect history. Candidates, decisions, review history and proposal contents cannot be edited after saving.

It **reads** these tables from other modules: `catalog_products`, `catalog_rows`, `catalog_jobs`, `catalog_audit`, `vendors`, `stock_watch`, `stock_messages`, `stock_proposals`, `stock_policies`, `qualification_jobs`, `buyers`, `items`, `users`, `enquiries`, `buyer_rfq_workflow`, `buyer_rfq_extractions`, `buyer_rfq_revisions`, `buyer_intent_reviews`, `buyer_intent_assessments`. It writes to the shared `buyer_audit_log` and `buyer_workflow_events`.

## Settings (env vars)
| Name | What it controls |
|---|---|
| `BUYER_MATCH_AI_AUTHORIZED` | Set to `1` to allow the optional Gemini explanation. Default is off |

Other limits (freshness days, tolerances, score weights, candidate limit) are saved in the database through `/settings`, not env vars.

## Connections
- **Uses:** `buyer_intent` (sign-in guards, intent handoff, rules), `buyer_foundation` (evidence shape, prompt rules, events), `supplier_stock_monitor.domain` (supplier eligibility, stock records, freshness), `supplier_qualification.gemini` (shared Gemini client and quota), `supplier_discovery.storage` (database connection), `operations.api` (`enforce_action`, `enforce_configuration`), and the `langgraph` and `rapidfuzz` libraries.
- **Used by:** `agents/operations/api.py` imports `inventory`, `candidates`, `shortlist_data`, `quantity`, `digest`, `dump` and `settings`. `buyer_rfq/api.py` imports `digest`. `main.py` mounts the router and starts the worker.

## Console UI
`frontend/components/console/BuyerMatchDashboard.tsx` and `AlternativeSourcing.tsx` (the Alternative Sourcing tab). The Buyer Requirements tab shows a blocker when there is no verified inventory.

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_buyer_matching.py` | Rules, units, inventory trust, full match and review flow, invalidation, restart and retry, AI switch, permissions |
| `backend/tests/test_alternative_sourcing.py` | Sourcing requests: gap rule, dedupe, blocked research, lead links, status rules, re-run, permissions |
| `backend/tests/test_perf_matching.py` | The faster list, summary, shortlists and sync give the same answers as the old code, and the inventory is read once per request |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_buyer_matching.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/requirement-import.md](context/requirement-import.md) | How buyer requests are brought in and cleaned up |
| [context/inventory-sourcing.md](context/inventory-sourcing.md) | Which supplier offers count as trustworthy |
| [context/scoring-engine.md](context/scoring-engine.md) | Hard rules, scoring, ranking, splitting, optional AI |
| [context/shortlist-review.md](context/shortlist-review.md) | Candidate decisions and sourcing proposals |
| [context/alternative-sourcing.md](context/alternative-sourcing.md) | Sourcing requests when no verified offer exists |
| [context/invalidation-clarification.md](context/invalidation-clarification.md) | When results go stale and how clarification works |

## Known gaps

Related open questions: OQ-006, OQ-007, OQ-017 (#6), in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- Matching never sends anything or reserves stock. Quotes are a later step outside this module.
- Portal-submitted lots are checked with `eligibility(portal_stock=True)` (see the supplier_stock_monitor README, OQ-053). Alternative sourcing counts "offers verified" only when a verified offer comes from a vendor linked to one of the request's candidates. Lead details and `/sourcing/leads` are admin-only.
- Old `items` rows are never treated as verified offers. Only published catalog offers count.
- Foreign exchange, margins and freight are not handled. A budget in another currency stays "unknown".
- Only one job can run at a time (the setting `max_running` is fixed at 1).
- The worker wakes every 5 seconds, so a queued job can wait a few seconds.
- The run route also starts a background task for each job, besides the worker loop. The database allows only one running job, so the extra start just does nothing. This double path looks unplanned.
- A "Needs Clarification" note cannot be cleared through the API. It only goes away when a new requirement version and new job are made. Whether this is intended is unclear.
- A requirement can only be made for a buyer whose country is known and outside Asia. Otherwise the reply is 422 with the reason. Existing requirements are not changed.
- New indexes: `buyer_match_candidates(job_id)` and `buyer_match_events(processed)`.
- The offer list is now read once per request (list, summary, shortlists and the sync pass), not once per job. One request still reads every catalog product, which takes about 2 seconds at 5,000 products. The export quotes list still reads it once per sales record. See OQ-033.

## Changes 2026-12-02
- Material matching uses families (see context/scoring-engine.md).
- Export (door-to-door) delivery check by country rule instead of exact place match.
- New route `POST /api/v1/buyer-matching/requirements/{id}/revise` (Admin): makes a new revision that needs review again (see context/requirement-import.md).
- Shortlist responses carry `allocation_rows`; the UI shows a table.
## Assigned Supplier Managers

Supplier Managers can import approved requirements, run deterministic matching and prepare a shortlist for an RFQ assigned to them in Buyer Conversations. Assignment is checked again when a queued job runs and before results are saved. The manager sees cost-redacted candidate data. Super Admin still approves the shortlist and the quotation.
