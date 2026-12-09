# Buyer Discovery

> Finds possible new buyers on the public web and puts them in a list for an admin to approve or reject.
> Last verified against code: 2026-12-09

## What it does
An admin sets a search scope (country, city, industry, product). The module then searches the web, reads the company pages it is allowed to open, and saves each company it can prove exists as a "lead". Every lead waits in "Pending Review" until a person approves, rejects, or marks it as a duplicate. This module does not email buyers or place orders. Live web use is switched off by default.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes, login guard, lead review, start a job |
| `management.py` | Settings, pause/resume of the schedule, activity list (attached to the same router) |
| `control.py` | Read-only checks before a run ("blockers") and the preview |
| `workflow.py` | Small LangGraph wrapper that calls the research step; also holds the live on/off switch |
| `providers.py` | Search (SearXNG or DuckDuckGo via SerpApi), page crawl, query building |
| `candidates.py` | Checks a page and decides if it looks like a buyer |
| `ai.py` | Optional one-call Gemini enrichment |
| `jobs.py` | Runs one job from start to finish and saves leads |
| `progress.py` | Writes the current stage and the running report |
| `scheduler.py` | Background loop for recurring jobs |
| `storage.py` | Database helpers, duplicate check, saving a lead |
| `schema.sql` | Table definitions |

## API routes
Prefix: `/api/v1/buyer-discovery`. Guard: `admin` (any signed-in user can use GET; every non-GET call needs the admin role).
| Method + path | Purpose |
|---|---|
| GET `/summary` | Counts, status, provider readiness, blockers |
| GET `/leads` | Search and page through leads (20 per page) |
| GET `/leads/{id}` | One lead with its sources and activity |
| POST `/leads/{id}/review` | Approve, reject, mark duplicate, or reopen a lead |
| GET `/jobs` | Last 100 jobs with their reports |
| POST `/preview` | Show queries, limits and blockers without running |
| POST `/jobs` | Queue a research job (needs the live switch on and a confirmation flag) |
| GET / POST `/settings` | Read or save the research scope |
| POST `/automation/{action}` | `pause` or `resume` the recurring schedule |
| GET `/activity` | Last 100 activity rows |
| GET `/buyers` | Existing buyers (id and name), used for linking |

## Background work
- `scheduler.py:worker` loops every 5 seconds. `backend/main.py` starts it with `register_buyer_scheduler(app)`.
- `scheduler.py:recover` runs at start-up in `main.py`. It marks any job left Queued or Running as Failed. It does not retry.
- Manual jobs run as a FastAPI background task started by `POST /jobs`.

## Data it owns
Schema is in `schema.sql`, applied by `storage.py:migrate` (called from `main.py`).
- `buyer_discovery_leads`, `buyer_discovery_sources`, `buyer_discovery_jobs`, `buyer_discovery_job_reports`, `buyer_discovery_activity`, `buyer_discovery_schedule` (one row), `buyer_discovery_ai_runs`.
- Reads from other places: `buyers` (duplicates and linking), `users` and `sessions` (login), and the shared search ledger of supplier discovery (allowance count).

## Settings (env vars)
| Name | What it controls |
|---|---|
| `BUYER_DISCOVERY_LIVE_ENABLED` | Must be `1` to run any job. Default off. |
| `BUYER_DISCOVERY_AI_AUTHORIZED` | Must be `1` to allow the Gemini call. Default off. |
| `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED` | Must be `1` to resume or run the recurring schedule. Default off. |
| `BUYER_DISCOVERY_SEARXNG_URL` | Address of the approved private SearXNG server (listed in `backend/.env.example`). |

Settings borrowed from supplier discovery: `SERPAPI_API_KEY`, `DISCOVERY_SOURCE_POLICY`, `DISCOVERY_ALLOWED_DOMAINS`, `DISCOVERY_SEED_URLS`. No values are written here.

## Connections
- **Uses:** `agents/supplier_discovery` (DuckDuckGo via SerpApi or configured SearXNG, shared usage ledger, safe page fetch and HTML extraction), `agents/supplier_qualification` (Gemini client, evidence model), `buyer_foundation` (AI prompt), `agents/operations` (approval check on settings changes).
- **Used by:** `main.py`. `buyer_intent/sources.py` reads approved leads that are linked to a buyer.

## Console UI
- `frontend/components/console/BuyerDiscoveryManager.tsx` (main admin screen, including the summary and lead table)
- `frontend/components/console/BuyerResearchReadiness.tsx` (pending leads and a link)
- Agent page: `frontend/app/console/(app)/admin/agents/[id]/page.tsx`

## Tests
| Test file | What it checks |
|---|---|
| `test_buyer_discovery.py` | Routes, jobs, review flow |
| `test_buyer_candidates.py` | Candidate checks from page text |
| `test_buyer_management.py` | Settings and schedule controls |
| `test_buyer_scheduler.py` | Scheduler tick and recovery |
| `test_perf_buyer_duplicates.py` | The faster duplicate check finds the same matches as checking every row, including near-duplicate names |
| `test_buyer_v2.py` | International mode and later changes |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_buyer_discovery.py -q` (tests were not run for this document).

## In-depth context files
| File | Topic |
|---|---|
| [context/providers-source-policy.md](context/providers-source-policy.md) | Search providers, allowlist, safety switches |
| [context/job-lifecycle.md](context/job-lifecycle.md) | How one job runs and ends |
| [context/candidate-ai-scoring.md](context/candidate-ai-scoring.md) | Deciding if a page is a buyer; optional AI |
| [context/lead-management.md](context/lead-management.md) | Review, duplicates, settings, approval checks |
| [context/scheduler.md](context/scheduler.md) | Recurring jobs and restart recovery |

## Known gaps

Related open questions: OQ-002, OQ-007, OQ-009, OQ-017 (#2, #3, #5), in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- For normal (non-international) jobs, the code sets a new lead back to "Pending Review" right after saving. This may hide a "Duplicate" status. Unclear if intended.
- The `failed` and `skipped` columns on jobs are never filled in.
- Only the SearXNG address is listed in `backend/.env.example`. The other three buyer switches are not.
- GET routes allow any signed-in user, not only admins.
- Country comes from the page data first, then from the website's country-code domain, then from the page text (only if the text names exactly one country). If it is still unknown, the page is excluded with the reason "Unknown geography" and is never treated as eligible. The lead table has no review state for that case (its status list is fixed), so these pages are not saved. See OQ-029.
- Google Maps and Yelp listing URLs are blocked by the shared generic crawler. Google Places restricts copying and storing Places content outside Google services; Yelp Places content has a 24-hour cache limit and Yelp says commercial analysis is not permitted for Places integrations. Use a source only if its terms cover the intended lead research, retention and business use.
- Country lookup (`geography.py`) reads `countries_m49.json` (UN M49 plus Taiwan; the region column is used for names, not for eligibility) and `country_aliases.json` (common names like Holland, Ivory Coast, UK, Turkiye, and ISO alpha-3 codes). Accents are ignored. `frontend/lib/trade/geography.ts` holds a copy of both tables, and `test_buyer_v2.py` fails if the two drift apart. After editing either table, update the other.
- `lead_limit` now applies in every mode, not only international.
- Buyer market rule (D-008/D-038): a buyer is eligible in the Gulf (Saudi Arabia, UAE, Qatar, Kuwait, Bahrain, Oman), the UK, the USA or the 27 EU countries. `geography.py` `buyer_market()` checks this, and `market_group()` returns Gulf, UK, EU or USA. Pakistan and other out-of-scope countries remain excluded. An unknown or blank country is never eligible. Gulf countries are in Western Asia, so they are allowed by name, not by region.
- Approving a lead with a linked buyer checks that buyer's own country with the same rule. A country outside the target markets, or an unknown or blank one, gives a 422.
- New indexes: `buyer_discovery_leads(status)` and `(linked_buyer_id)`.
- `storage.duplicates()` now asks SQL for only the leads that share the website domain or have a name key of a similar length, and only buyers whose name is long enough, before the fuzzy 92 percent check. The answer is the same as before. See OQ-032.

## Security notes (2026-12-01)
- Console sessions are looked up through `core/auth.py` (`session_user`). The database holds sha256(cookie), so old plaintext session rows no longer match and users sign in again. The role rule of this API is unchanged.


## Lead quality fixes (2026-12-02)
Buyer queries now start from buyer segments (food manufacturer, e-commerce brand, 3PL and so on) with packaging sellers excluded, and every query uses the custom keywords. The search locale follows the target country. Directory and listing pages are refused. Industry tags are chosen by the strongest evidence, and 3PL pages are no longer "packaging wholesaler". Details: [context/lead-quality.md](context/lead-quality.md).


## Restricted directory platforms (2026-12-08)
Google Maps, Google Maps short links and Yelp URLs are explicitly rejected from crawler evidence. See [provider source policy](context/providers-source-policy.md) and D-037.

## External source status (2026-12-09)
Only DuckDuckGo via the shared SerpApi adapter and an optional private SearXNG endpoint are connected. TED, SAM.gov public opportunities, Companies House and Census are researched candidates only; no adapter, credentials or live calls are configured. Census is for aggregate market sizing, not named lead generation. See the [source policy](context/providers-source-policy.md) and [external provider register](../../../deliverables/deployment/EXTERNAL_PROVIDERS.md).
