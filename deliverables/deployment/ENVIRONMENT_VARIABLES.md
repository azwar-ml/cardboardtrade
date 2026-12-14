# Environment variables

For deployment set an absolute shared `TRADE_DATA_DIR`, a shared unique
`TRADE_DEPLOYMENT_ID`, `PUBLIC_ORIGIN` for Compose, an initial admin user and
password, and the internal `BACKEND_URL`. Set `SUPPLIER_PUBLIC_URL` on both
services to the bare HTTPS origin used by supplier and buyer invitation links.
Loopback HTTP is suitable for local tests. Configure CORS and admin origins
to the same external origin. Set trusted proxy hops only when they match
the actual reverse proxy topology. Keep backend-only provider credentials and
webhook configuration out of frontend env files.

The workstation configuration contained Gemini, SerpApi, Resend and webhook
credential entries. Cloudinary authenticated using its backend URL. The local backend file had no configured invitation origin. The Compose config now supplies the
same configured public origin to both services. Provider modes and API gates
must be set explicitly for live execution. Omitted optional values use the
defaults documented in backend/.env.example and frontend/.env.example.

The following name-only index comes from literal process-environment reads in
the repository. Dynamic families include `GEMINI_API_KEY_1` through
`GEMINI_API_KEY_15`, `BACKEND_URL_<SERVICE>` and workload-specific provider
flags. Review the source beside each name for its default and required scope.

| Variable | Example readers |
|---|---|
| `AGENTS_API_URL` | frontend/lib/trade/buyer-portal.ts, frontend/lib/trade/supplier-onboarding.ts, frontend/lib/trade/supplier-portal.ts |
| `BACKEND_URL` | frontend/lib/trade/backend-proxy.ts, frontend/lib/trade/buyer-portal.ts, frontend/lib/trade/supplier-onboarding.ts |
| `BASH_SOURCE` | scripts/linux-pilot.sh |
| `BUYER_CRAWLEE_ENABLED` | backend/buyer_foundation/providers.py |
| `BUYER_DISCOVERY_AI_AUTHORIZED` | backend/agents/buyer_discovery/ai.py |
| `BUYER_DISCOVERY_LIVE_ENABLED` | backend/agents/buyer_discovery/workflow.py |
| `BUYER_DISCOVERY_SCHEDULE_AUTHORIZED` | backend/agents/buyer_discovery/management.py, backend/agents/buyer_discovery/scheduler.py |
| `BUYER_DISCOVERY_SEARXNG_URL` | backend/agents/buyer_discovery/providers.py |
| `BUYER_EMAIL_MODE` | backend/buyer_foundation/providers.py |
| `BUYER_INTENT_AI_AUTHORIZED` | backend/agents/buyer_intent/ai.py |
| `BUYER_MATCH_AI_AUTHORIZED` | backend/agents/buyer_matching/ai.py |
| `BUYER_SEARCH_PROVIDER` | backend/buyer_foundation/providers.py |
| `CAP_DAYS` | frontend/lib/trade/match.ts |
| `CARDBOARD_CORS_ORIGINS` | scripts/windows-pilot.ps1 |
| `CARDBOARD_DISABLE_PROVIDERS` | backend/core/settings.py, deploy/compose.single-host.yml, scripts/windows-pilot.ps1 |
| `CARDBOARD_PILOT_BASE` | scripts/linux-pilot.sh |
| `CARDBOARD_PILOT_DATA` | scripts/linux-pilot.sh |
| `CARDBOARD_PILOT_MINIMUM_MARGIN` | backend/agents/operations/quote_pilot.py, scripts/windows-pilot.ps1 |
| `CARDBOARD_PROFILE` | backend/core/services.py, frontend/app/console/(app)/admin/agents/[id]/page.tsx, scripts/windows-pilot.ps1 |
| `CARDBOARD_QUOTE_PILOT` | backend/agents/operations/quote_pilot.py, scripts/windows-pilot.ps1 |
| `CARDBOARD_RECOVERY_MODE` | backend/agents/supplier_discovery/api.py, backend/agents/supplier_discovery/portal.py, backend/agents/supplier_discovery/workflow.py |
| `CARDBOARD_RUN_MIGRATIONS` | scripts/windows-pilot.ps1 |
| `CARDBOARD_RUN_RECOVERY` | scripts/windows-pilot.ps1 |
| `CARDBOARD_SERVICES` | scripts/windows-pilot.ps1 |
| `CARDBOARD_TRUST_CLIENT_IP_HEADER` | backend/core/auth.py |
| `CARDBOARD_WORKERS` | scripts/windows-pilot.ps1 |
| `CATALOG_ALLOW_DEMO_INPUT` | backend/agents/supplier_catalog_intake/storage.py |
| `CFR_ESTIMATE_LABEL` | frontend/app/api/console/inventory/export/route.ts, frontend/app/console/(app)/admin/pricing/page.tsx, frontend/app/console/(app)/inventory/page.tsx |
| `CFR_ESTIMATE_NOTE` | frontend/lib/trade/mail.ts |
| `CHOICE_NOTES` | frontend/lib/trade/template.ts |
| `CLOUDINARY_ARCHIVE_NAMESPACE` | backend/core/document_archive.py |
| `CLOUDINARY_CLOUD_NAME` | backend/core/document_archive.py |
| `CONSOLE_ADMIN_EMAIL` | frontend/lib/trade/seed.ts |
| `CONSOLE_ADMIN_PASSWORD` | frontend/lib/trade/seed.ts |
| `CONTROLLED_TEST_PREFIX` | frontend/lib/trade/dashboard.ts |
| `DISCOVERY_ADMIN_ORIGINS` | backend/core/auth.py, scripts/windows-pilot.ps1 |
| `DISCOVERY_ALLOWED_DOMAINS` | backend/agents/supplier_discovery/providers.py |
| `DISCOVERY_SCHEDULE_` | backend/agents/supplier_discovery/scheduling.py |
| `DISCOVERY_SCHEDULE_SECONDS` | backend/agents/supplier_discovery/scheduling.py |
| `DISCOVERY_SEED_URLS` | backend/agents/supplier_discovery/providers.py |
| `DISCOVERY_SOURCE_POLICY` | backend/agents/supplier_discovery/providers.py |
| `DISCOVERY_TEST_MODE` | backend/agents/supplier_discovery/providers.py |
| `FX_FALLBACK` | frontend/lib/trade/pricing-math.ts |
| `GEMINI_API_KEY` | backend/buyer_foundation/providers.py |
| `HOST` | backend/run.py |
| `MAIL_FROM` | frontend/lib/trade/mail.ts |
| `NEXT_TELEMETRY_DISABLED` | scripts/windows-pilot.ps1 |
| `NODE_ENV` | frontend/app/login/page.tsx, frontend/lib/trade/auth.ts |
| `PORT` | backend/run.py |
| `PUBLIC_ORIGIN` | deploy/compose.single-host.yml |
| `RESEND_API_KEY` | backend/agents/supplier_stock_monitor/mail.py |
| `SERPAPI_API_KEY` | backend/agents/supplier_discovery/providers.py, backend/buyer_foundation/providers.py |
| `SESSION_COOKIE` | frontend/lib/trade/dashboard.ts |
| `STOCK_EMAIL_MODE` | backend/agents/supplier_discovery/portal.py, backend/agents/supplier_stock_monitor/mail.py, deploy/compose.single-host.yml |
| `STOCK_ENVIRONMENT` | backend/agents/supplier_discovery/portal.py, backend/agents/supplier_stock_monitor/mail.py |
| `STOCK_INBOUND_AUTHORIZED` | backend/agents/supplier_stock_monitor/mail.py, scripts/windows-pilot.ps1 |
| `STOCK_LIVE_SEND_AUTHORIZATION` | backend/agents/supplier_stock_monitor/mail.py, scripts/windows-pilot.ps1 |
| `STOCK_MAIL_FROM` | backend/agents/supplier_stock_monitor/mail.py |
| `STOCK_REPLY_TO` | backend/agents/supplier_stock_monitor/mail.py |
| `STOCK_REQUIRE_MALWARE_SCAN` | backend/agents/supplier_stock_monitor/attachments.py |
| `STOCK_RESEND_DOMAIN_VERIFIED` | backend/agents/supplier_stock_monitor/mail.py |
| `STOCK_TRUSTED_AUTHSERV_ID` | backend/agents/supplier_stock_monitor/mail.py |
| `STOCK_WEBHOOK_SECRET` | backend/agents/supplier_stock_monitor/mail.py |
| `SUPPLIER_EMAIL_MODE` | backend/agents/supplier_discovery/portal.py, scripts/windows-pilot.ps1 |
| `SUPPLIER_INVITE_DAYS` | backend/agents/supplier_discovery/portal.py, backend/agents/supplier_discovery/workspace.py |
| `SUPPLIER_PUBLIC_URL` | backend/agents/supplier_discovery/portal.py, frontend/app/console/(app)/buyer-conversations/access/page.tsx, scripts/windows-pilot.ps1 |
| `SUPPLIER_REQUIRE_MALWARE_SCAN` | backend/agents/supplier_discovery/portal.py |
| `SUPPLIER_RESET_EMAIL_AUTHORIZED` | backend/agents/supplier_discovery/portal.py |
| `TARGET_MARKET_LABEL` | frontend/lib/trade/geography.ts |
| `TRADE_DATA_DIR` | backend/catalog_qa.py, backend/core/db.py, backend/stock_qa.py |
| `TRADE_DEPLOYMENT_ID` | backend/core/db.py, deploy/compose.single-host.yml, frontend/lib/trade/backend-proxy.ts |
| `TRUSTED_PROXY_HOPS` | frontend/lib/trade/client-ip.ts |
| `UVICORN_ACCESS_LOG` | backend/run.py |
