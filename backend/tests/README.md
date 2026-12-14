# Backend tests

> What each test file covers, how to run them, and which scripts here are manual or touch real services.
> Last verified against code: 2026-12-01

## How to run
From the repo root:

```
cd backend
.venv\Scripts\python -m pytest tests -q
```

One file:

```
cd backend
.venv\Scripts\python -m pytest tests/test_operations.py -q
```

One test: add `::test_name` after the file name. Install test tools first with `requirements-dev.txt` if pytest is missing.

## Safety: what `conftest.py` does
`conftest.py` runs for every test (an automatic fixture). It:
- Clears `SERPAPI_API_KEY`, so tests have no search key.
- Stops the supplier discovery provider from reading keys out of `.env`.
- Empties the Gemini settings, so no Gemini key is used.
- Wraps `httpx` so that any real HTTP call to `api.resend.com`, `serpapi.com` (or a subdomain) or any `googleapis.com` host raises an error. Calls are allowed only if the client uses `httpx.MockTransport`.

So the normal test run cannot spend provider credits or send email. Many tests also point `TRADE_DATA_DIR` at a temporary folder (`tmp_path`), so they do not touch `frontend/data/trade.db`. Do not remove this protection.

## Automated tests (run by pytest)
| Test file | What it covers | Module |
|---|---|---|
| `test_agent_registry.py` | The `/api/v1/agents` list and its statuses | `main.py`, `catalog_metadata.py` |
| `test_automation.py` | Supplier discovery automation: scheduling, search budget, extraction | `agents/supplier_discovery` |
| `test_discovery.py` | Supplier discovery: sources, crawling safety, search providers, leads | `agents/supplier_discovery` |
| `test_scheduler_runtime.py` | Discovery scheduler runtime and restart behaviour | `agents/supplier_discovery`, `main.py` |
| `test_supplier_categories.py` | Supplier category handling and recorded category errors (uses `fixtures/recorded_supplier_category_errors.json`) | `supplier_discovery`, `supplier_qualification` |
| `test_qualification.py` | Supplier qualification jobs, evidence, comparison, verification | `agents/supplier_qualification` |
| `test_gemini_workloads.py` | Gemini key and model use by workload, quota rules | `supplier_qualification` (Gemini), `supplier_discovery` |
| `test_flat_gemini_schemas.py` | The flat JSON schemas sent to Gemini | `supplier_qualification` |
| `test_catalog_intake.py` | Catalog file import, parsing, normalising, publishing | `agents/supplier_catalog_intake` |
| `test_stock_monitor.py` | Stock requests, proposals, workflow, drafts | `agents/supplier_stock_monitor` |
| `test_hardening_batch.py` | Draft send suppression, opt-out/decline handling, Pakistan eligibility, duplicate draft, follow-up timing | `agents/supplier_stock_monitor` |
| `test_hardening_batch_b.py` | Portal confirm date, diagnostics, duplicate matching, catalog preload, qualification queue, new indexes | `supplier_discovery`, `supplier_catalog_intake`, `supplier_qualification` |
| `test_email_drafts.py` | Email draft safety (mail handling) | `supplier_stock_monitor` (`drafts.py`, `mail.py`) |
| `test_email_workspace.py` | The email and RFQ workspace | `supplier_stock_monitor` (`email_workspace.py`), `buyer_rfq` |
| `test_resend_integration.py` | Resend email sending and webhook handling, with mocked HTTP | `supplier_stock_monitor` |
| `test_supplier_ecosystem.py` | The four supplier agents working together | supplier modules |
| `test_buyer_foundation.py` | Shared buyer contracts, events, permissions, prompts | `buyer_foundation` |
| `test_buyer_candidates.py` | Buyer lead candidate extraction | `agents/buyer_discovery` |
| `test_buyer_discovery.py` | Buyer discovery jobs | `agents/buyer_discovery` |
| `test_buyer_management.py` | Buyer discovery settings and provider management | `agents/buyer_discovery` |
| `test_buyer_scheduler.py` | Buyer discovery scheduler | `agents/buyer_discovery` |
| `test_buyer_v2.py` | Buyer discovery version 2 flow | `agents/buyer_discovery` |
| `test_buyer_rfq_intake.py` | RFQ intake from enquiries | `agents/buyer_rfq` |
| `test_buyer_rfq_extraction.py` | RFQ extraction rules | `agents/buyer_rfq` |
| `test_rfq_review.py` | RFQ review steps | `agents/buyer_rfq` |
| `test_buyer_intent.py` | Buyer intent scoring, workers and reviews | `agents/buyer_intent` |
| `test_buyer_matching.py` | Matching buyer needs to stock, shortlists | `agents/buyer_matching` |
| `test_perf_matching.py` | Faster matching lists give the same answers as the old code; inventory read once per request (S1) | `agents/buyer_matching` |
| `test_perf_buyer_duplicates.py` | Faster duplicate check finds the same matches as the full scan (S4) | `agents/buyer_discovery/storage.py` |
| `test_perf_qualification.py` | Price list paging and SQL-filtered price comparison match the old results (S7) | `agents/supplier_qualification` |
| `test_operations.py` | Operations policies, quote checks, authorization, legacy guards, worker recovery under policy | `agents/operations` (plus callers) |
| `test_export_quotes.py` | Freight and sales maths, migration, review gates. Also holds some buyer discovery tests | `agents/export_quotes` (and `buyer_discovery`) |

The "what it covers" column comes from the file names, the imports and the test names. I did not run the tests or read every one in full.

## Manual and live scripts (not run by pytest)
These files are not named `test_*.py`, so pytest skips them.

**Offline lead quality (`bench_lead_quality.py`).** From `backend`, run:

```sh
CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock PYTHONPATH=. python tests/bench_lead_quality.py
```

The report includes role, market, and lead acceptance scores, duplicate precision and recall, evidence coverage, and each case's result. It uses 24 fictional company pages and 12 labeled identity pairs from [the corpus](fixtures/lead_quality_corpus.json). Evidence coverage counts eligible pages the extractor missed, so rejecting a difficult lead cannot improve the score. The script installs a socket guard before loading application code and runs duplicate lookups in memory. These are post-fetch fixture measurements. Live search yield, purchasing intent, and real-world accuracy need separate evidence.

**Benchmark (`bench_perf.py`).** Manual, not collected by pytest. `build <folder>` makes a synthetic database (200 suppliers, 5,000 catalog products with fresh stock, 500 buyer leads, 300 buyers, 300 match jobs, 2,000 price references); `run <folder>` times the hot paths on a throw-away copy and counts SQL statements. It never touches `frontend/data/trade.db`. Add `--match-jobs 12` to keep matching runs short, and `--legacy` to time the old per-job inventory read.

**Local QA servers (`serve_*.py`).** Each starts a backend on fake data in a disposable folder, so a person or a browser script can click through the console. They are meant to use fixtures and no real providers.
| Script | Purpose |
|---|---|
| `serve_automatic_qa.py` | Automatic supplier discovery. Search replies are mocked, but it does crawl real public pages under the safety rules |
| `serve_buyer_acceptance.py` | Buyer acceptance run |
| `serve_buyer_v2.py` | Buyer discovery version 2 |
| `serve_intent_acceptance.py` | Buyer intent acceptance |
| `serve_match_acceptance.py` | Buyer matching acceptance |
| `serve_qualification_qa.py` | Qualification, with fixture research and AI |
| `serve_qualification_reports.py` | Read-only view of saved real qualification reports |
| `serve_resend_qa.py` | Resend email, offline |
| `serve_rfq_acceptance.py` | RFQ acceptance |
| `serve_supplier_final_qa.py` | Four-agent supplier acceptance |
| `serve_supplier_walkthrough_qa.py` | Four-agent supplier walkthrough |

**Live scripts. WARNING: these call real outside services and can use up paid or limited quotas.** Only run them on purpose, with a disposable database.
| Script | Purpose |
|---|---|
| `verify_background_live.py` | Opt-in live website and scheduler check |
| `verify_flat_extraction_live.py` | Two real Gemini extraction requests |
| `verify_gemini_workloads_live.py` | Real Gemini check |
| `verify_qualification_live.py` | One real Gemini probe |
| `run_real_qualification_demo.py` | Real evidence demo, in stages |

Also note: `serve_qualification_reports.py` and the live scripts import from the backend folder directly, so they may read the normal database settings unless you set `TRADE_DATA_DIR` first. Check the top of each file before running it (unclear for some).

## Manual scripts and hashed sessions
Since 2026-12-01, console sessions are stored as sha256(token), not as the raw token. The database keeps only the hash.

Some manual scripts still insert raw tokens. Before you use them, they must hash the token first:
`hashlib.sha256(token.encode()).hexdigest()`

The scripts that need this change are:
- `backend/verify_buyer_connection.py`
- `backend/tests/serve_*.py`
- `backend/tests/verify_background_live.py`

For any manual or QA run, set `CARDBOARD_DISABLE_PROVIDERS=1`. It blanks every provider key, so the run cannot use real keys. See [backend/core/README.md](../core/README.md).

## Known gaps
- No test clearly covers export quote request matching (the `verified_quote_ids` list).
- `test_export_quotes.py` mixes export quote tests with buyer discovery tests. Splitting it would make it easier to find things.
- `test_email_drafts.py` has only one test.

## Provider-disabled audit (2026-12-14)

The pre-deployment audit completed all 781 unique tests on Python 3.12.6 using
three non-overlapping batches and targeted retests. Latest results all passed;
this was not one uninterrupted final invocation. Evidence and superseded failures
are in `docs/qa/pre-deployment/` (local and ignored by Git).

Mocked search and Resend adapters now substitute synthetic credential readers
alongside their in-memory HTTP transports. This lets contract tests exercise
provider responses with `CARDBOARD_DISABLE_PROVIDERS=1` still set. The shared
real-provider HTTP guard remains active. The file-key refresh test is
configuration-only and uses in-memory dotenv data; it explicitly overrides the
kill switch for that test. Email workspace health explicitly tests that the kill
switch reports a configured-but-disabled key as unavailable.

On restricted Windows runs, pytest temporary-lock creation and Node worker
spawning may require an approved execution context. Use a new dedicated
`--basetemp` directory for each run; do not reuse or delete unrelated temp data.
