# Final QA report — 2026-12-14

General browser regression moved from **6/16 to 16/16**. Browser QA: 16 passed, 0 failed.
The tests now exercise governed publication, evidenced stock, eligible synthetic
buyers, gross margin pricing, current permissions and all ten connected dashboards.
The independent supplier/buyer portal browser test passed through private document
sharing, logged invoices/payments and shipment/delivery milestones on the release lock. A first rerun exposed a test race after staff reassignment. Waiting for the save response resolved it and the complete rerun passed.

Full backend run: **781 executed, 0 failures, 0 errors and 0 skipped**. Two additional private archive tests
passed against mocked HTTP, bringing the backend total to 783 with no failures. The previous audit counted 781 distinct backend
tests across batches and retests. The new Node run result is **9 passed, 0 failed and 0 skipped**.
Clean npm ci, ESLint, Next production build and its TypeScript check passed on the release lock. The 16 browser cases were rerun against that build.
Node 24 and Python 3.12.6 were tested on Windows. Linux dependency resolution
passed its dry run. Container deployment remains pending.

Python advisories **16 → 0**. npm advisories **0 → 5**.
SQLite integrity passed and all 141 canonical tables retained their logical rows
with zero foreign-key violations. New storage and an existing database copy were
initialized and rerun successfully. No real payments or bookings were created.

Discovery, qualification, inventory, matching, margin and quotation, email
approval, finance and shipment invariants were exercised across complementary
controlled tests. A single transaction spanning real delivery, both portal
invites, commercial negotiation, settlement and final completion remains open.
No release certification is implied for production or distributed deployment.
