# Supplier Discovery repair and local acceptance

## Verified research history

| Metric | Canonical result (PKT) |
|---|---|
| Last completed research | Job #7, 23 November 2026 at 11:27:28.112 |
| Last discovery with new suppliers | Job #5, 19 November 2026 at 15:42:01.829, with four new candidates and three duplicate links |
| Latest outcome | Job #7, Completed, with zero new, zero duplicates, zero failed and 12 recorded skips |
| Canonical counts | 13 leads, 7 jobs, 32 search results, 36 attempts, 13 sources and 52 activity entries |

The old Overview query selected the most recent completed job with a positive new-plus-duplicates count. Zero-result completions were excluded by SQL. The new Overview displays separate completion, discovery and outcome metrics.

Job #7 was created at 11:27:24.766 PKT. The row records the Scheduled trigger, scheduler actor, and automatic rotation index 1. The schedule records its ID as the last job. Those records support scheduler execution. Current recovery-mode health establishes that recurring execution is suspended now. The stored history does not establish when recovery mode was enabled.

The query was **Pakistan packaging manufacturer cardboard Karachi**, via DuckDuckGo/SerpApi. The job logged 11 results and zero queued for crawling. Ten failed the configured domain allowlist and one was classified as a listing or irrelevant result. The twelfth stored skip was a job-level entry for no permitted results or seed URLs. It had no candidate URL. The dashboard preserves the 12 stored skips and shows 11 URL-level outcomes separately. Historical evidence does not establish the exact number of provider requests for this job. New automatic jobs record per-job search reservations and cache reuse.

Job #6 was a **Public sources** job, from 18:46:06.438 to 18:46:23.230 PKT on 20 November. Its recorded counts are all zero. It recorded two public website evidence entries, linked in the dashboard. [Supplier profile](https://packagesconvertors.com.pk/company-profile/) · [Supplier packaging](https://packagesconvertors.com.pk/packaging/)

## Schedule and quota

- Supplier Discovery remains enabled in saved configuration with a 48-hour interval and rotation cursor 2. The backend is in recovery mode. Next execution is absent. Settings displays the saved due timestamp and the dashboard separately states that there is no scheduled execution in the current runtime.
- The saved due time in the pre-work backup was 25 November at 11:27:24.766 PKT. Canonical data now shows 25 November at 14:30:07.744 PKT. The updated timestamp and actor were also changed. The enabled flag, cadence, rotation criteria, cursor and last job ID were unchanged. Buyer Discovery scheduling remains disabled.
- This billing cycle's application budget is 9 of 20 used, 11 remaining, with a 50-search provider reserve. The backup's last confirmed SerpApi balance was 243, checked at 11:27:25.228 PKT on 23 November. The current saved balance is 242, checked at 14:30:07.712 PKT on 23 November. Its recorded renewal date is 17 December 2026. The 242 is a saved account snapshot.
- Admin schedule saves validate scope and the interval, persist with an audit entry, and preserve a configured custom rotation cadence on pause/resume. Fixture tests use disposable SQLite databases. Run Now previews scope, provider, cache, potential credit use, local allowance, account snapshot and scheduler runtime. Starting an automatic search requires a separate confirmation.
- Live provider execution was outside this acceptance. An uncached search requires an authorized Admin, working credentials, a successful fresh provider allowance check and budget above the configured reserve. Source policy and robots checks still apply. Browser acceptance stopped at the preview.

## Local acceptance

Authenticated Chromium verified the actual localhost dashboard and compared schedule and completion fields with canonical SQLite. It exercised supplier filters, Job #7 and Job #6 history and evidence, editable interval, saved-state reload, enabled Pause and disabled Resume controls, invalid manual URL validation, preview and cancellation, a controlled backend outage and Retry, desktop and mobile, and adjacent Supplier Qualification, Catalog Intake, Stock Monitor, and Buyer Discovery summary connectivity. The browser allowed only same-origin GET/HEAD and the read-only research preview POST. The rebuilt app was restarted in recovery mode.

1. [Desktop overview](browser-agent01/01-overview.png)
2. [Job #7 diagnostics](browser-agent01/02-job-7.png)
3. [Job #6 public evidence](browser-agent01/03-job-6.png)
4. [Settings and research preview](browser-agent01/04-settings-preview.png)
5. [Mobile overview](browser-agent01/05-mobile.png)

## Data preservation and release decision

A WAL-consistent pre-work backup and fingerprint manifest were created. The backup and canonical database passed SQLite integrity checks. Canonical foreign-key check returned no violations. An early comparison matched all 98 tables. The final strict comparison did **not** match the original snapshot. The backup manifest was reproduced from the backup file. It covers 727 rows across 98 tables. Canonical SQLite contains 732 rows with the same schema fingerprint. Of 98 tables, 93 matched exactly. Three tables only appended draft-related data: two draft rows, two revision rows and one recipient row. Existing rows in those three tables matched. Two existing rows differed: the Supplier Discovery schedule row and the discovery ledger account snapshot. Local search usage stayed at 9. All original research jobs, evidence and attempts matched. The comparison establishes the changes but does not establish their origin. No restore was performed. No database migration was needed.

**Supplier Discovery is ready for deployment-team review. Strict zero-data-loss acceptance remains blocked** because two original rows differ from the pre-work snapshot. No staging, production or unsupervised external readiness is asserted.

## Verification commands

From the repository root, run the integrity verifier with the retained pre-work manifest:

```powershell
python scripts/verify-business-integrity.py "$env:TEMP/cardboard-agent01-2c79ee85-d57b-476c-acbd-abb355d65b90/baseline.json" --compare
```

Backend suite from `backend`: `.venv/Scripts/python.exe -m pytest tests -q -p no:cacheprovider`. The final full backend run passed all 397 tests and reported four dependency deprecation or end-of-life warnings. The separate targeted Discovery, automation and runtime run passed all 59 tests.

From `frontend`: `npm.cmd run lint`, `node node_modules/typescript/bin/tsc --noEmit --incremental false`, `npm.cmd run build`, and `node scripts/supplier-discovery-repair-browser.mjs`. ESLint, direct TypeScript, the production build and authenticated Chromium passed. Supplier Discovery Python compilation passed.

## Implementation files

- Backend: `backend/agents/supplier_discovery/api.py`, `diagnostics.py`, `providers.py`, `scheduling.py`, and `workflow.py`
- Backend regressions: `backend/tests/test_discovery.py` and `backend/tests/test_automation.py`
- Frontend: `frontend/components/console/SupplierDiscovery.tsx`
- Browser acceptance: `frontend/scripts/supplier-discovery-repair-browser.mjs`
