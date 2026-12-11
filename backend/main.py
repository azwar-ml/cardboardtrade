import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# Also support the existing `uvicorn main:app --app-dir backend` run command.
load_dotenv(Path(__file__).with_name('.env'))

from agents.catalog_metadata import AGENT_METADATA
from agents.supplier_discovery.api import router as discovery_router
from core.db import connection, now, database_fingerprint, database_path  # noqa: F401
from agents.supplier_discovery.storage import migrate  # noqa: F401
from core.migrate import run_migrations
from core.services import SERVICES, WORKERS, enabled_services, enabled_workers, flag, cors_origins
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
from agents.supplier_stock_monitor.email_workspace import router as email_workspace_router, migrate as migrate_email_workspace
from agents.supplier_stock_monitor.workflow_console import router as workflow_console_router
from agents.supplier_stock_monitor.workflow import worker as stock_worker, recover as recover_stock
from buyer_foundation.storage import migrate as migrate_buyer_foundation
from agents.buyer_discovery.api import router as buyer_discovery_router
from agents.buyer_discovery.storage import migrate as migrate_buyer_discovery
from agents.buyer_discovery.scheduler import register as register_buyer_scheduler, recover as recover_buyer_scheduler
from agents.buyer_rfq.storage import migrate as migrate_buyer_rfq
from agents.buyer_rfq.storage import recover as recover_buyer_rfq
from agents.buyer_rfq.api import router as buyer_rfq_router
from agents.buyer_rfq.customer_quotes import router as buyer_portal_router, staff_router as buyer_deal_threads_router
from agents.buyer_rfq.finance import router as buyer_finance_router
from agents.buyer_rfq.shipments import router as buyer_shipments_router
from agents.buyer_rfq.price_evidence import router as buyer_price_evidence_router
from agents.buyer_intent.api import router as buyer_intent_router
from agents.buyer_intent.storage import migrate as migrate_buyer_intent
from agents.buyer_intent.service import recover as recover_buyer_intent,worker as buyer_intent_worker
from agents.buyer_matching.api import router as buyer_matching_router
from agents.buyer_matching.storage import migrate as migrate_buyer_matching
from agents.buyer_matching.service import recover as recover_buyer_matching,worker as buyer_matching_worker
from agents.operations.api import migrate as migrate_operations, router as operations_router
from agents.export_quotes.api import router as export_quotes_router
from agents.operations.legacy import router as legacy_operations_router
from agents.operations.product_margins import router as product_margins_router
from agents.supplier_discovery.onboarding import router as supplier_onboarding_router
from agents.supplier_discovery.portal import router as supplier_portal_router

def _recover_discovery():
    with connection() as conn:
        conn.execute("UPDATE discovery_jobs SET status='Failed',stage='Interrupted',error='Service restarted',finished_at=? WHERE status IN ('Queued','Running')", (now(),))


def _recover_qualification():
    with connection() as conn:
        conn.execute("UPDATE qualification_jobs SET status='Failed',error='Service restarted',finished_at=? WHERE status='Running'", (now(),))


# Worker registry: name -> (recover function, start function, app.state attribute that holds the task).
# Order matters only for readability; recovery always runs before that worker starts.
def _start(factory, name=None):
    return lambda app: asyncio.create_task(factory(), name=name)


WORKER_REGISTRY = {
    'buyer_matching': (recover_buyer_matching, _start(buyer_matching_worker, 'buyer-matching-worker'), 'buyer_matching_task'),
    'buyer_intent': (recover_buyer_intent, _start(buyer_intent_worker, 'buyer-intent-worker'), 'buyer_intent_task'),
    'buyer_discovery': (recover_buyer_scheduler, register_buyer_scheduler, 'buyer_scheduler_task'),
    'stock': (recover_stock, _start(stock_worker), 'stock_task'),
    'catalog': (recover_catalog, _start(catalog_worker), 'catalog_task'),
    'discovery': (_recover_discovery, _start(scheduler, 'supplier-discovery-scheduler'), 'discovery_scheduler_task'),
    'qualification': (_recover_qualification, _start(qualification_worker), 'qualification_task'),
}
assert set(WORKER_REGISTRY) == set(WORKERS)


def recovery_mode():
    return os.getenv('CARDBOARD_RECOVERY_MODE') == '1'


@asynccontextmanager
async def lifespan(app):
    app.state.worker_tasks = {}
    for _, _, attribute in WORKER_REGISTRY.values():  # forget tasks from an earlier start of this app object
        if hasattr(app.state, attribute):
            delattr(app.state, attribute)
    if flag('CARDBOARD_RUN_MIGRATIONS'):
        run_migrations()
    if recovery_mode():
        yield
        return
    run_recovery = flag('CARDBOARD_RUN_RECOVERY')
    if run_recovery and 'buyer_rfq' in enabled_services():
        recover_buyer_rfq(connection)
    enabled = enabled_workers()
    for name in WORKERS:
        if name not in enabled:
            continue
        recover, start, attribute = WORKER_REGISTRY[name]
        if run_recovery:
            recover()
        task = start(app)
        setattr(app.state, attribute, task)
        app.state.worker_tasks[name] = task
    yield
    tasks = list(app.state.worker_tasks.values())
    for task in tasks:
        task.cancel()
    # return_exceptions: a worker that already died with an error must not stop the others from being awaited.
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="Cardboard Package API", version="1.4.0", lifespan=lifespan)
ROUTERS = {
    'discovery': (discovery_router,),
    'supplier_portal': (supplier_onboarding_router, supplier_portal_router),
    'qualification': (qualification_router,),
    'catalog': (catalog_router,),
    'stock': (stock_router, draft_router, email_workspace_router, workflow_console_router, stock_webhooks),
    'buyer_discovery': (buyer_discovery_router,),
    'buyer_rfq': (buyer_rfq_router, buyer_portal_router, buyer_deal_threads_router, buyer_finance_router, buyer_shipments_router, buyer_price_evidence_router),
    'buyer_intent': (buyer_intent_router,),
    'buyer_matching': (buyer_matching_router,),
    'operations': (operations_router, legacy_operations_router, product_margins_router),
    'export_quotes': (export_quotes_router,),
}
assert set(ROUTERS) == set(SERVICES)
for _service in enabled_services():
    for _router in ROUTERS[_service]:
        app.include_router(_router)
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
    allow_origins=cors_origins(),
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


@app.get("/livez")
def livez():
    return {"status": "alive"}


@app.get("/readyz")
def readyz():
    """Ready = database answers and every worker this process should run is still running."""
    problems = []
    try:
        with connection() as conn:
            conn.execute('SELECT 1').fetchone()
    except Exception as exc:
        problems.append(f'database: {type(exc).__name__}')
    if not recovery_mode():
        tasks = getattr(app.state, 'worker_tasks', {})
        for name in enabled_workers():
            task = tasks.get(name)
            if task is None or task.done():
                problems.append(f'worker {name} not running')
    body = {"status": "ready" if not problems else "not ready", "problems": problems,
            "services": list(enabled_services()), "workers": list(enabled_workers())}
    return JSONResponse(body, status_code=200 if not problems else 503)


@app.get("/api/v1/agents")
def agents():
    result = []
    for agent in AGENT_METADATA:
        identifier = agent['id']
        if identifier in ('supplier-catalog', 'supplier-stock'):
            status, mode = 'implemented-development', 'development'
        elif identifier in ('supplier-discovery', 'supplier-qualification'):
            status, mode = 'implemented', 'live'
        else:
            status, mode = 'implemented-locally-tested', 'internal-review'
        result.append({**agent, 'status': status, 'mode': mode, 'metrics': {}, 'activity': []})
    return {'mode': 'metadata', 'agents': result}
