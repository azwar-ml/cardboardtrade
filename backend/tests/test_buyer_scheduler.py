import asyncio
from types import SimpleNamespace
from agents.buyer_discovery import storage,scheduler

def setup_db(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path))
    storage.migrate()

def test_disabled_and_live_gate(tmp_path,monkeypatch):
    setup_db(tmp_path,monkeypatch)
    monkeypatch.setenv('BUYER_DISCOVERY_LIVE_ENABLED','0')
    assert scheduler.tick('2026-11-20T10:00:00Z') is None
    with storage.connection() as c:
        c.execute("UPDATE buyer_discovery_schedule SET enabled=1,next_run_at='2026-11-19T00:00:00Z'")
    assert scheduler.tick('2026-11-20T10:00:00Z') is None
    with storage.connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_discovery_jobs').fetchone()[0]==0
        assert c.execute('SELECT last_error FROM buyer_discovery_schedule').fetchone()[0]=='Buyer live execution disabled'

def test_claim_concurrency_restart_and_pause(tmp_path,monkeypatch):
    setup_db(tmp_path,monkeypatch)
    with storage.connection() as c:c.execute("UPDATE buyer_discovery_schedule SET enabled=1,next_run_at='2026-11-19T00:00:00Z'")
    claim=scheduler.tick('2026-11-20T10:00:00Z',check=lambda f:None)
    assert claim[0]==1
    assert scheduler.tick('2026-11-23T10:00:00Z',check=lambda f:None) is None
    scheduler.recover()
    with storage.connection() as c:
        assert c.execute('SELECT status FROM buyer_discovery_jobs').fetchone()[0]=='Failed'
        assert c.execute('SELECT enabled FROM buyer_discovery_schedule').fetchone()[0]==1
        c.execute('UPDATE buyer_discovery_schedule SET enabled=0,next_run_at=NULL')
    assert scheduler.tick('2026-11-23T10:00:00Z',check=lambda f:None) is None

def test_exactly_one_registered_worker(monkeypatch):
    calls=[]
    async def fake_worker():calls.append('started');await asyncio.Event().wait()
    monkeypatch.setattr(scheduler,'worker',fake_worker)
    async def scenario():
        app=SimpleNamespace(state=SimpleNamespace())
        first=scheduler.register(app)
        assert scheduler.register(app) is first
        await asyncio.sleep(0)
        assert calls==['started']
        first.cancel()
        try:await first
        except asyncio.CancelledError:pass
    asyncio.run(scenario())

def test_provider_policy_and_budget_blocks(monkeypatch):
    monkeypatch.setattr(scheduler,'live_enabled',lambda:True)
    monkeypatch.setattr(scheduler,'configuration',lambda:{'search_configured':False})
    assert scheduler.readiness({'country':'United States'})=='Search provider unavailable'
    monkeypatch.setattr(scheduler,'configuration',lambda:{'search_configured':True})
    assert scheduler.readiness({'country':'United States'})=='Buyer allowed domains required'
    monkeypatch.setattr(scheduler,'usage_status',lambda:{'used':20,'limit':20,'paused_reason':None})
    assert scheduler.readiness({'country':'United States','source_policy':'public'})=='Search budget exhausted'

def test_worker_uses_shared_executor_once(monkeypatch):
    calls=[]
    monkeypatch.setattr(scheduler,'tick',lambda:(1,{'source_policy':'allowlist'}))
    monkeypatch.setattr(scheduler,'run_job',lambda *args:calls.append(args))
    async def scenario():
        task=asyncio.create_task(scheduler.worker())
        for _ in range(100):
            if calls:break
            await asyncio.sleep(.01)
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass
        assert len(calls)==1
    asyncio.run(scenario())
