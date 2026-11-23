import asyncio
import contextlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Also support the existing `uvicorn main:app --app-dir backend` run command.
load_dotenv(Path(__file__).with_name('.env'))

from agents.mock_catalog import MOCK_AGENTS
from agents.supplier_discovery.api import router
from agents.supplier_discovery.storage import migrate, connection, now, database_fingerprint
from agents.supplier_discovery.workflow import scheduler, scheduler_runtime
from agents.supplier_qualification.api import router as qualification_router
from agents.supplier_qualification.storage import migrate as migrate_qualification
from agents.supplier_qualification.workflow import worker as qualification_worker
from agents.supplier_catalog_intake.api import router as catalog_router
from agents.supplier_catalog_intake.storage import migrate as migrate_catalog
from agents.supplier_catalog_intake.workflow import worker as catalog_worker, recover as recover_catalog
from agents.supplier_catalog_intake.limits import CatalogBodyLimit
from agents.supplier_stock_monitor.api import router as stock_router, webhooks as stock_webhooks, StockBodyLimit
from agents.supplier_stock_monitor.storage import migrate as migrate_stock
from agents.supplier_stock_monitor.drafts import router as draft_router, migrate as migrate_drafts
from agents.supplier_stock_monitor.workflow_console import router as workflow_console_router
from agents.supplier_stock_monitor.workflow import worker as stock_worker, recover as recover_stock
from buyer_foundation.storage import migrate as migrate_buyer_foundation
from agents.buyer_discovery.api import router as buyer_discovery_router
from agents.buyer_discovery.storage import migrate as migrate_buyer_discovery
from agents.buyer_discovery.scheduler import register as register_buyer_scheduler, recover as recover_buyer_scheduler
from agents.buyer_rfq.storage import migrate as migrate_buyer_rfq
from agents.buyer_rfq.storage import recover as recover_buyer_rfq
from agents.buyer_rfq.api import router as buyer_rfq_router
from agents.buyer_intent.api import router as buyer_intent_router
from agents.buyer_intent.storage import migrate as migrate_buyer_intent
from agents.buyer_intent.service import recover as recover_buyer_intent,worker as buyer_intent_worker
from agents.buyer_matching.api import router as buyer_matching_router
from agents.buyer_matching.storage import migrate as migrate_buyer_matching
from agents.buyer_matching.service import recover as recover_buyer_matching,worker as buyer_matching_worker
from agents.operations.api import migrate as migrate_operations, router as operations_router
from agents.operations.legacy import router as legacy_operations_router

@asynccontextmanager
async def lifespan(app):
    migrate()
    migrate_qualification()
    migrate_catalog()
    migrate_stock()
    migrate_drafts()
    migrate_buyer_foundation(connection)
    migrate_buyer_discovery(connection)
    migrate_buyer_rfq(connection)
    migrate_buyer_intent()
    migrate_buyer_matching()
    migrate_operations()
    if os.getenv('CARDBOARD_RECOVERY_MODE') == '1':
        yield
        return
    recover_buyer_rfq(connection)
    recover_buyer_intent()
    recover_buyer_matching()
    match_task=asyncio.create_task(buyer_matching_worker(),name='buyer-matching-worker')
    app.state.buyer_matching_task=match_task
    intent_task=asyncio.create_task(buyer_intent_worker(),name='buyer-intent-worker')
    app.state.buyer_intent_task=intent_task
    recover_buyer_scheduler()
    buyer_task=register_buyer_scheduler(app)
    recover_stock()
    stock_task = asyncio.create_task(stock_worker())
    app.state.stock_task = stock_task
    recover_catalog()
    catalog_task = asyncio.create_task(catalog_worker())
    with connection() as conn:
        conn.execute("UPDATE discovery_jobs SET status='Failed',stage='Interrupted',error='Service restarted',finished_at=? WHERE status IN ('Queued','Running')", (now(),))
    task = asyncio.create_task(scheduler(), name='supplier-discovery-scheduler')
    app.state.discovery_scheduler_task = task
    with connection() as conn:
        conn.execute("UPDATE qualification_jobs SET status='Failed',error='Service restarted',finished_at=? WHERE status='Running'", (now(),))
    qualification_task = asyncio.create_task(qualification_worker())
    yield
    match_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await match_task
    intent_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await intent_task
    buyer_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await buyer_task
    task.cancel()
    qualification_task.cancel()
    catalog_task.cancel()
    stock_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    with contextlib.suppress(asyncio.CancelledError):
        await qualification_task
    with contextlib.suppress(asyncio.CancelledError):
        await catalog_task
    with contextlib.suppress(asyncio.CancelledError):
        await stock_task


app = FastAPI(title="Cardboard Package API", version="1.4.0", lifespan=lifespan)
app.include_router(router)
app.include_router(qualification_router)
app.include_router(catalog_router)
app.include_router(stock_router)
app.include_router(draft_router)
app.include_router(workflow_console_router)
app.include_router(stock_webhooks)
app.include_router(buyer_discovery_router)
app.include_router(buyer_rfq_router)
app.include_router(buyer_intent_router)
app.include_router(buyer_matching_router)
app.include_router(operations_router)
app.include_router(legacy_operations_router)
app.add_middleware(StockBodyLimit)
app.add_middleware(CatalogBodyLimit)


@app.middleware('http')
async def identify_database(request, call_next):
    response = await call_next(request)
    response.headers['X-Trade-Database'] = database_fingerprint()
    return response


@app.get('/runtime/email-operations')
def email_operations_runtime():
    return {'contract': 3, 'recovery_mode': os.getenv('CARDBOARD_RECOVERY_MODE') == '1'}
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    import os
    task = getattr(app.state, 'discovery_scheduler_task', None)
    buyer_task = getattr(app.state, 'buyer_scheduler_task', None)
    intent_task = getattr(app.state, 'buyer_intent_task', None)
    match_task = getattr(app.state, 'buyer_matching_task', None)
    return {"status": "ok", "service": "cardboard-package", "version": app.version,
            "process_id": os.getpid(), "database_fingerprint": database_fingerprint(),
            "buyer_scheduler": {"registered":buyer_task is not None,"running":buyer_task is not None and not buyer_task.done()},
            "buyer_intent_worker": {"registered":intent_task is not None,"running":intent_task is not None and not intent_task.done()},
            "buyer_matching_worker": {"registered":match_task is not None,"running":match_task is not None and not match_task.done()},
            "discovery_scheduler": {"registered": task is not None,
                                    "running": task is not None and not task.done(),
                                    "poll_seconds": 5, **scheduler_runtime},
            "capabilities": ["supplier-stock", "supplier-catalog", "supplier-qualification", "market-comparison", "gemini-analysis", "supplier-discovery", "automatic-supplier-search", "discovery-scheduler", "duckduckgo-serpapi", "discovery-cancellation", "rotating-48h-automation", "provider-billing-cycle-budget", "buyer-discovery", "buyer-rfq", "buyer-intent", "buyer-matching", "email-operations", "operations-evaluations"],
            "mode": "recovery" if os.getenv('CARDBOARD_RECOVERY_MODE') == '1' else "normal"}


@app.get("/api/v1/agents")
def agents():
    return {"mode": "mixed", "agents": [
        {**agent, "status": "implemented-development", "mode": "development", "metrics": {},
         "activity": ["Implemented Admin workflow; production activation is separate",
                      "Real email delivery is disabled in normal local development" if agent['id'] == 'supplier-stock' else "Catalog publication requires Admin approval"]}
        if agent['id'] in ('supplier-catalog', 'supplier-stock') else
        {**agent, "mode": "live", "metrics": {}, "activity": ["Admin authentication required for live discovery records"]}
        if agent['id'] in ('supplier-discovery', 'supplier-qualification') else
        {**agent,"status":"implemented-locally-tested","mode":"internal-review","metrics":{},"activity":[]}
        if agent['id'] in ('buyer-discovery', 'buyer-rfq', 'buyer-intent','buyer-matching') else {**agent, "mode": "demo"} for agent in MOCK_AGENTS
    ]}
