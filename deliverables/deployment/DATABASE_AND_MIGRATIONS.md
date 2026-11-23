# Database and migrations

The canonical database is frontend/data/trade.db. FastAPI and Next.js share it through TRADE_DATA_DIR. Keep related private file storage with the database backup. This release adds four tables and three indexes after existing supplier and buyer migrations. No starter policies are seeded.

| Table | Purpose |
|---|---|
| ops_policy_versions | Admin-authored policy snapshots |
| ops_evaluations | Quote cost, findings, source versions, policy bindings, correlation IDs and completed scan history |
| ops_decisions | One reasoned Admin decision per reviewable evaluation |
| ops_audit | Policy, evaluation and decision activity |

FastAPI lifespan runs the Operations DDL in a single immediate transaction using IF NOT EXISTS. Evaluate, persist and audit use the same write transaction. Canonical reruns are deduplicated by fingerprint. Policy version, source version, request, and computed outcome contribute to the key. Operations evaluations run synchronously and are persisted only when complete.

## Backup and restore

1. Put the backup and baseline manifest in a restricted directory outside the deploy checkout. Run python scripts/verify-business-integrity.py BASELINE --backup BACKUP. The SQLite Online Backup API captures committed WAL state and verifies that the backup manifest and integrity check match.
2. Test the backup in an isolated environment and take a separate backup of private files. Record the path fingerprint from /health.
3. Start with CARDBOARD_RECOVERY_MODE=1 and verify PRAGMA integrity_check and PRAGMA foreign_key_check. Before Operations writes, run python scripts/verify-business-integrity.py BASELINE --compare-operations-migration BACKUP. This requires original schema and original row fingerprints to match and only the expected empty tables and indexes to be present.
4. For code rollback, retain additive tables and roll back both services together. A database restore discards subsequent writes. Quiesce both services, preserve the current database and sidecar files, verify the chosen backup, and restore it with its matching private files to a clean data directory. Recheck the fingerprint and health before serving traffic.

For PostgreSQL, port both runtime stores together. Review SQLite JSON queries, uniqueness semantics, BEGIN IMMEDIATE lock assumptions, foreign keys, identity generation, timestamps and Decimal strings. Replace SQLite write serialization with appropriate row locks or serializable transactions. Preserve provider idempotency keys and approval bindings through migration and reconcile immutable event and audit counts before cutover.

If independent users log in during validation, the strict comparison will report a session-table difference. Review that delta first. The optional --allow-new-sessions switch accepts only appended session rows and requires all original sessions and all other original tables to match.

## Business-record counts after restart

| Area | Canonical counts |
|---|---|
| Supplier research | 13 candidates, 13 source rows, 7 jobs, 36 attempts, 32 search results, 52 activity entries |
| Supplier qualification | 18 jobs, 32 evidence rows, 11 AI usage entries |
| Catalog | 1 pending workbook import, 53 original rows, 2 audit records, 0 published offers |
| Stock | 0 monitoring policies, 0 watch rows, 0 stock changes, 1 quarantined inbound message |
| Buyers | 30 account rows, 31 contact rows, 2 genuine research leads and 2 research source rows |
| Buyer processing | 1 closed RFQ, 3 RFQ events, 0 intent assessments, 0 matching jobs, 0 shortlists |
| Inventory | 31 vendor rows, 189 legacy inventory rows excluded from verified matching |
| Email | 1 draft, 5 revisions, 2 approval records, 5 approval audit rows, 2 attachments, 0 send attempts, 1 historical delivery event |
| Operations | 0 policy versions, evaluations, review decisions and audit rows |
