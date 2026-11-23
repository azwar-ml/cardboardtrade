# Final release candidate

## Verdict

Review candidate for deployment engineering. Staging and production acceptance require separate environment-specific tests. Localhost stays in recovery mode.

## Legacy write inventory and disposition

| Next.js code path | Classification and disposition |
|---|---|
| Vendor list and detail server actions | Protected prospect creation, profile and status changes use typed FastAPI mutations. New records start as prospects. Activating a supplier or changing an active supplier identity requires matching independent qualification evidence and explicit review. Blocking a supplier takes online legacy items offline in the same transaction. |
| Buyer list and detail server actions | Protected account creation, profile/status changes, contact writes and purchase/RFQ history use authenticated, guarded FastAPI mutations. Activity retries use a durable request key. The activity ledger is separate from native RFQ approval. |
| Pricing and Freight admin page | Protected FX, margin and freight settings write only through the authoritative FastAPI transactions. Freight validates the complete lane/origin set. Unchanged field values return without writes. |
| User admin page | Protected account creation, role changes, activation and password reset use the authoritative Admin transaction. Role, password and activation changes revoke prior sessions. The existing Node login password format is retained. |
| Upload detail, uploads utility and seed | Removed legacy publication and supplier auto-activation. Existing uploads, files and archived rows remain viewable. Source documents use Catalog Intake for review and publication. Rechecks apply only to pending legacy uploads. The generated demo publisher is confined to bootstrap and retains explicit demo marking. It cannot approve suppliers or replace their existing lots. |
| Public request and discovery helper | Public intake persists requests and pending candidates with provenance. This remains an intake path with no approval, provider call or publication. |
| Authentication, database schema and settings helpers | Login attempts, cookies and SQLite session lifecycle are bookkeeping. Schema initialization and fixture/bootstrap preferences do not provide an interactive protected mutation route. Console display queries remain read-only. |
| Legacy sendout pages and sendout utility | Deprecated local preview and outbox workflow. Draft selections, status and rendered file bookkeeping remain direct SQLite writes for local artifacts. The transport is stream-only. Commercial provider submission and approval continue through guarded Email Operations. |
| Agent proxies | Discovery, Qualification, Catalog, Stock, RFQ, Buyer Intent, Matching and Operations forward to their authoritative backend endpoints. They do not perform native approval writes in Next.js. |

## Policy coverage and concurrency

- The legacy server-action client sends the existing session cookie and a database identity fingerprint. The mutation service rejects a mismatched database before writing. The service checks Admin access, typed input, source evidence where applicable, and compares the submitted record-state fingerprint within an immediate SQLite transaction.
- Supplier changes use the current supplier qualification rule. Buyer state, contacts and activity use the buyer requirement approval rule. Pricing, freight and account administration use the agent configuration rule. Native Catalog, Stock, RFQ, Matching, Pricing and Email protection remains in their existing business services.
- Updates and attributable audit entries commit together. Configured denials roll back the protected write and persist the attempted decision in the separate audit transaction established by Policy Guard. Stale competing updates receive a conflict. Replayed unchanged requests do not repeat inventory side effects or audit writes.
- Focused fixtures exercised an unauthorized role, wrong database fingerprint, activation without verified independent identity, a configured block, two competing updates from the same displayed snapshot, and idempotent repeat. Freight, user session revocation, buyer contact and buyer activity writes also exercised the guarded bridge. Accepted browser testing on the canonical database is limited to validation failure and a pricing no-op. Other moved forms load in the same authenticated console. Business-write acceptance resides in the disposable fixtures.
- Commercial-role decision forms now require Admin access at the server action and authoritative backend. The existing signed webhook, catalog proof, inventory source evidence and exact draft protections remain authoritative.

## Cross-process inventory crash drill

The fixture runs the real supplier intake, qualification, catalog and stock services on a disposable SQLite database. Native pending proposals act as durable work items. Approval and publication share a single SQLite transaction, including its immediate write lock. There is no separate persisted approval claim that must be recovered independently.

| Boundary | Injection and verified condition |
|---|---|
| Before approval claim | Process exits before acquiring the write lock. Proposal stays pending, and catalog inventory is unchanged. |
| After lock, before publication | Process exits after BEGIN IMMEDIATE. Restart opens the database and runs stock recovery. No approval or inventory event persists. |
| Inside publication | Temporary trigger exits after the catalog product insert. The row remains approved for retry and no catalog product survives. A second trigger exits during stock approval after pending stock writes and the stock event insert. The entire approval rolls back. |
| Retry after restart | The stock approval process is restarted, interrupted again during execution, restarted again and allowed to commit. The approved inventory and source/version state advance once. |
| After publication, before acknowledgement | The process exits after the commit and before its caller can acknowledge the result. Retrying native approval reuses the persisted result. Exactly one inventory approval audit and stock event remain. |
| During matching invalidation | The process exits after starting invalidation and before its event acknowledgement commits. The committed inventory event stays unprocessed, no partial invalidation survives, and a restarted reconciler writes one invalidation and acknowledges the event. Replaying reconciliation reproduces neither write. |

The drill checks SQLite integrity and foreign keys across each recovery case. Matching reconciliation now acquires an immediate transaction before reading stale candidates and marking events processed, so another writer cannot interleave a new event with that acknowledgement.

## Canonical and provider constraints

The pre-work WAL-consistent snapshot covers 98 tables. All fixture offers, inventory changes, accounts and worker interruptions run outside canonical. No schema additions were needed. Supplier Discovery retains its saved enabled 48-hour interval and Buyer Discovery remains disabled. Both runtime schedulers stay paused in recovery mode. Live external sends and paid providers stay disabled during acceptance.

## Staging prerequisites

- Deploy using the verified service build and one coordinated worker topology until staging confirms its concurrency, failover and operator recovery. Confirm service-to-service authentication, origin configuration and shared database binding.
- Verify a supported Python environment, staging backups and restoration, authorization configuration, provider DNS and signed webhook integration, private storage and monitored queue reconciliation.
- Run the required staging acceptance with separate provider authorizations. Fixture results and localhost checks establish engineering behavior within their tested scope.

## Recorded results

- Final backend run passed 393 tests with four existing dependency warnings. The inventory subprocess drill also passed a focused rerun that required the resulting proposal to be Approved at the next version, its request to be Completed, and one approval audit, stock event and matching invalidation.
- Python compilation, direct TypeScript, ESLint and production build passed. Authenticated Chromium passed on all ten agent dashboards and Email Operations. Legacy pricing rejected an invalid exchange rate. Pricing and freight unchanged saves passed through the real server actions and retained their saved settings after refresh. Vendor, buyer, upload and account screens loaded with no browser page errors.
- SQLite integrity returned ok and foreign-key checks found no violations. All 98 table fingerprints, schema, schedules and original key IDs matched the pre-work backup after the browser run. Canonical send attempts remain at zero. Both localhost scheduler workers remain paused.
- Fixture actor choices and legacy forms now use Admin-only mutations for governed master records. A Sales session can still view the existing records. Local-only sendout bookkeeping and public pending intake retain their separate documented scope.
- Evidence paths are browser/results.json, browser/legacy-results.json and browser/legacy-pricing.png.

Backend changes are in backend/agents/operations/legacy.py, backend/main.py and the matching reconciliation service. Frontend changes are in the vendor and buyer list/detail pages, account and pricing admin pages, legacy upload detail, trade bootstrap/upload helpers and trade/legacy-actions.ts. The regression and browser cases are in backend/tests/test_operations.py and frontend/scripts/handoff-browser-baseline.mjs.
