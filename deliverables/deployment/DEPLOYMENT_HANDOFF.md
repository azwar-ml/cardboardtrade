# Deployment handoff

## 2026-12-01 rollout notes

- Restart the frontend and the backend together. Sessions are now hashed, so everyone signs in again once. Old session rows are kept, but they no longer match.
- Set `TRADE_DEPLOYMENT_ID` to the same value on both services.
- Set `TRUSTED_PROXY_HOPS` (frontend) and `CARDBOARD_TRUST_CLIENT_IP_HEADER=1` (backend) only when the backend can be reached only through Next, behind a known proxy. Otherwise leave them off.
- Export quotes need a one-time verified-backup migration (`backend/agents/export_quotes/migration.py`) before `/export-quotes` works. Run it only with owner approval, and only after a backup.
- Use `CARDBOARD_DISABLE_PROVIDERS=1` for any QA run.

## Email/RFQ workspace supplement (2026-11-23)

Email Operations at `/console/admin/email-operations` now provides Overview, Inbox, Compose, Drafts, Outbox, Sent, Quarantine & Review, RFQ Processing, and Settings & Health. Its new typed FastAPI prefix is `/api/v1/stock/email-workspace`; the existing guarded draft prefix remains `/api/v1/stock/drafts`. Additive startup migration creates `email_message_state`, `email_rfq_processing`, and `email_rfq_processing_status`. No new dependency or provider was added.

Use `start-local.ps1 -RecoveryMode` for deployment review. It forces mock email mode, disables inbound authorization and live send, and suppresses workers. Verify anonymous workspace access returns 401. Use `scripts/verify-business-integrity.py --compare-email-workspace-migration` with a pre-start backup to prove all original rows and schedules are unchanged. Run `node scripts/email-rfq-workspace-browser.mjs` from `frontend` only against an authenticated local Admin session; it blocks non-read browser requests except a deliberately invalid draft validation request.

Full implementation, endpoint behavior, migration constraints, provider gates, test totals, screenshots and current release verdict are in `EMAIL_RFQ_WORKSPACE_HANDOFF.md`.

Cardboard Package is a B2B supplier and buyer operations console. Next.js serves the protected console on port 3000. FastAPI serves business APIs and workers on loopback port 8000. Both use the same SQLite database under frontend/data. The frontend API routes forward the session cookie to the agent APIs. Backend checks still apply.

The AI Control Center links to Supplier Discovery, Supplier Qualification, Supplier Catalog Intake, Supplier Stock Monitor, Buyer Discovery, Buyer RFQ Triage, Buyer Intent Signals, Buyer Match Assistant, Pricing & Margin Guard, and Policy & Data Guard. Email Operations has its own Admin dashboard for drafts, attachments, approval, outbox and quarantine. The Operations agents provide internal evaluation and review workflows with the coverage in TEN_AGENT_ACCEPTANCE.md.

## Services and startup

- Install frontend dependencies in frontend and backend dependencies from backend/requirements.txt and backend/requirements-dev.txt. The existing Windows launcher uses backend/.venv. Verify dependencies and Python support before provisioning. The test machine used Python 3.9 and emitted dependency end-of-life warnings.
- Configure TRADE_DATA_DIR in both services. Back up its existing trade.db and private files before startup. Do not seed over an existing deployment.
- Run .\start-local.ps1 -RecoveryMode from the root for local audit and migrations with worker loops suppressed. It checks the shared database fingerprint and agent contract. For a controlled foreground backend use backend\.venv\Scripts\python.exe backend\run.py with the same data directory and recovery settings.
- Run npm run build in frontend for production assets and npm run start to serve an existing build. Proxy defaults point to loopback port 8000. OPERATIONS_BACKEND_URL overrides the Operations proxy. Existing per-agent proxy variables are defined in frontend/app/api/console.
- Run python -m pytest -q from backend. Run node node_modules/typescript/bin/tsc --noEmit --incremental false, npm run lint, and npm run build from frontend.
- A valid active Admin session is required for the control center, Operations, and Email Operations. Sales access to Buyer Intent and Matching is scoped by role and account ownership. Run node scripts/handoff-browser-baseline.mjs from frontend against an authenticated localhost instance to collect read-only browser evidence.

Provider environment names and activation gates are in EXTERNAL_PROVIDERS.md. Migrations, workers, remaining acceptance gaps, and release decisions are documented alongside this file.

## Changed files

| Area | Files |
|---|---|
| Operations API and storage | backend/agents/operations/api.py, pricing.py, schema.sql, backend/main.py |
| Matching fixes | backend/agents/buyer_matching/api.py, inventory.py |
| Backend verification | backend/tests/test_agent_registry.py, test_buyer_matching.py, test_operations.py |
| Agent dashboards and proxy | frontend/app/console/(app)/admin/agents/[id]/page.tsx, frontend/app/api/console/operations/[...path]/route.ts, frontend/components/console/OperationsDashboard.tsx, AgentOverview.tsx |
| Email privacy repair | frontend/components/console/EmailOperationsDashboard.tsx |
| Browser checks | frontend/scripts/handoff-browser-baseline.mjs, public-company-research-acceptance.mjs |
| Startup, integrity and handoff | start-local.ps1, scripts/verify-business-integrity.py, .gitignore and the Markdown files in this directory |

## Operations API

Both prefixes are under /api/v1/operations. Pricing has GET pricing/summary, pricing/history and pricing/audit, plus POST pricing/policy, pricing/evaluate and pricing/evaluations/{id}/review. Compliance has GET compliance/summary, compliance/history and compliance/audit, plus POST compliance/policy, compliance/scan and compliance/evaluations/{id}/review. History supports a page, decision outcome and dashboard view. Policies and reviews require a reason. Pricing also rechecks current evidence and validity before a review approval.

## Operations architecture supplement

See OPERATIONS_TECHNICAL_DESIGN.md for installed versions, shared components, provider boundaries and the test plan. POST pricing/evaluations/{id}/authorize returns the recorded Compliance decision and correlation ID. Only a current, complete single-allocation shortlist can be authorized by the present quote schema. This durable internal authorization does not release an email.

## Final integration pass

Pricing accepts the existing single-line request and a multi-allocation request with an approved shortlist ID and two to thirty allocation lines. The engine requires complete, unique shortlist coverage and a common quote currency. It checks each line against current supplier, inventory, quantity, unit, MOQ, price, and evidenced costs and FX before calculating consolidated Decimal totals. The existing shortlist engine continues to require comparable supplier currencies and specifications.

The quote binding endpoint is POST /api/v1/operations/pricing/evaluations/{id}/bind-draft. Set the pricing evaluation ID on a commercial draft in Email Operations, save the draft, and bind its ID and revision from the Pricing dashboard. A binding captures the pricing fingerprint, active Compliance policy, exact email revision and the digest of content, recipients and attachment metadata. A new binding invalidates any prior email approval for that draft, and a repeated identical binding reuses its audit record. Exact approval and current quote evidence are checked again before reserving a send attempt. An uncertain reservation remains an outbox reconciliation case.

Policy & Data Guard settings support action rules for supplier qualification decisions, catalog publication, inventory approval, manual RFQ progression and clarification capture, matching enqueue and retry, shortlist approval, pricing exceptions, and both standalone and supplier-stock outbound dispatch. Choose Allow, Block or Needs Review per action. Omitted rules inherit existing workflow controls. A guard case is versioned and audited. Reviewing it clears only the configured guard prerequisite. The original operator repeats the protected action, and the existing business checks still apply.

This pass reused the existing schema and added no dependencies. Exact quote binding protects drafts declared as quotes or previously bound. Free-text classification of unmarked generic drafts and a single all-agent acceptance lifecycle remain open.

Final-pass files include backend/agents/operations/{api,pricing}.py, buyer_matching/{api,service}.py, buyer_rfq/api.py, supplier_qualification/api.py, supplier_catalog_intake/api.py, and supplier_stock_monitor/{api,communications,drafts}.py. The frontend changes are in OperationsDashboard.tsx, EmailDrafts.tsx and handoff-browser-baseline.mjs. The joined integration fixture is in backend/tests/test_operations.py. The production schema was reused.

## Release-blocker closure

FINAL_ENGINEERING_ACCEPTANCE.md contains the current mutation-boundary inventory, dependency warning risk, joined trace and recovery drill. The full fixture and restart tests run with the same pytest command as the backend suite. Keep the mock/disabled provider configuration for acceptance. The new commercial default treats opaque attachments as requiring quote binding. Resolve classification exceptions through the Admin workflow before any external release.

## Release candidate handoff

FINAL_RELEASE_CANDIDATE.md records the legacy action dispositions, recovery drill and quality results. Next server actions call authenticated /api/v1/operations/legacy routes using the same database identity, with typed validation and immediate guarded transactions. Legacy uploads remain viewable. Use Catalog Intake for source-backed publication. Use Email Operations for authorized provider delivery. Both localhost schedulers remain paused in recovery mode.
