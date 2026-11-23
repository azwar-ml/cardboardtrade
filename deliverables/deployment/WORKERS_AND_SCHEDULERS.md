# Workers and schedulers

FastAPI lifespan runs recovery before starting the supplier discovery scheduler, qualification, catalog and stock workers, buyer discovery scheduler, intent worker, and matching worker. Recovery mode applies migrations and skips these startup recovery and worker loops. It is intended for safe inspection and staged startup. Request-triggered actions still require their own permissions and provider controls.

The baseline records Supplier Discovery enabled at 172800 seconds, with a saved next run of 25 November 2026 at 11:27 PKT. Buyer Discovery is disabled. Preserve both settings. BUYER_DISCOVERY_LIVE_ENABLED and BUYER_DISCOVERY_SCHEDULE_AUTHORIZED are additional controls. Verify the process's actual worker status at /health. Selecting normal startup can allow a saved, due schedule to run.

Before deploying, designate one coordinating worker process until scheduler election and cross-process recovery are proven. Inspect persisted queue status, attempt count, stale inputs and admin review state before retry. Persisted jobs interrupted by restart are handled by agent-specific recovery. Some paths mark interrupted work failed and require reviewed retry. Email Operations persists a send-attempt claim before provider submission and uses a provider idempotency key. Treat uncertain attempts as reconciliation cases. Operations quote and scan evaluations commit atomically and use no scheduled job.

Verify exactly-once business effects per workflow, including restart during work. The current fixture suites demonstrate selected recovery and deduplication paths. A coordinated production multi-process restart drill remains outstanding.
