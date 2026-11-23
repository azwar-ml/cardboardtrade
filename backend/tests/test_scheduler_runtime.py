import asyncio
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from test_discovery import database
from agents.supplier_discovery import storage, workflow, scheduling
from main import app


def test_lifespan_registers_scheduler_and_preserves_saved_future_job(database, monkeypatch):
    with storage.connection() as conn:
        scheduling.ensure_schedule(conn)
        conn.execute("UPDATE discovery_schedule SET enabled=1,interval_seconds=172800,next_run_at='2099-01-01T00:00:00.000Z' WHERE id=1")
        before = tuple(conn.execute('SELECT * FROM discovery_schedule').fetchone())
    monitor = AsyncMock()
    monkeypatch.setattr(workflow, 'monitor_account', monitor)
    # Two independent startups use the same disposable database and saved job.
    for _ in range(2):
        with TestClient(app) as client:
            for _ in range(30):
                state = client.get('/health').json()['discovery_scheduler']
                if state['last_success_at']:
                    break
                import time
                time.sleep(0.01)
            assert state['registered'] and state['running']
            assert state['last_tick_at'] and state['last_success_at']
            assert state['last_error'] is None
            assert state['poll_seconds'] == 5
            assert app.state.discovery_scheduler_task.get_name() == 'supplier-discovery-scheduler'
        assert app.state.discovery_scheduler_task.done()
    with storage.connection() as conn:
        assert tuple(conn.execute('SELECT * FROM discovery_schedule').fetchone()) == before
        assert conn.execute('SELECT count(*) FROM discovery_jobs').fetchone()[0] == 0
    assert monitor.await_count >= 2


def test_scheduler_records_failure_and_recovers_without_exposing_provider_error(monkeypatch):
    calls = 0

    async def tick():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError('Provider response may contain private data')

    async def sleep(_):
        if calls == 1:
            assert workflow.scheduler_runtime['last_error'] == 'Discovery scheduler iteration failed'
        else:
            raise asyncio.CancelledError()

    monkeypatch.setattr(workflow, 'scheduler_tick', tick)
    monkeypatch.setattr(workflow.asyncio, 'sleep', sleep)
    try:
        asyncio.run(workflow.scheduler())
    except asyncio.CancelledError:
        pass
    assert calls == 2
    assert workflow.scheduler_runtime['last_success_at']
    assert workflow.scheduler_runtime['last_error'] is None
