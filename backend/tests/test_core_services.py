"""Service and worker switches, migrations, health endpoints and job claims (all offline)."""
import asyncio
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import services
from core.migrate import run_migrations
from test_discovery import database  # noqa: F401  (fixture: temporary trade.db)

BACKEND = Path(__file__).resolve().parents[1]


def test_parse_names_default_is_everything():
    assert services.enabled_services({}) == services.SERVICES
    assert services.enabled_workers({'CARDBOARD_WORKERS': ' '}) == services.WORKERS
    assert services.enabled_workers({'CARDBOARD_WORKERS': 'all'}) == services.WORKERS


def test_parse_names_subset_and_unknown():
    assert services.enabled_services({'CARDBOARD_SERVICES': 'catalog, Stock'}) == ('catalog', 'stock')
    with pytest.raises(ValueError):
        services.enabled_workers({'CARDBOARD_WORKERS': 'catalog,typo'})


def test_parse_names_none_means_nothing():
    # An API-only process runs no workers; a worker-only process mounts no agent routers.
    assert services.enabled_workers({'CARDBOARD_WORKERS': 'none'}) == ()
    assert services.enabled_services({'CARDBOARD_SERVICES': 'None'}) == ()
    with pytest.raises(ValueError):
        services.enabled_workers({'CARDBOARD_WORKERS': 'none,catalog'})


def test_store_and_research_profiles_are_disjoint():
    store = {'CARDBOARD_PROFILE': 'store'}
    research = {'CARDBOARD_PROFILE': 'research'}
    assert services.enabled_services(store) == (
        'supplier_portal', 'catalog', 'stock', 'buyer_rfq',
        'buyer_matching', 'export_quotes', 'operations',
    )
    assert services.enabled_workers(store) == ('catalog', 'stock', 'buyer_matching')
    assert set(services.enabled_services(research)) == services.RESEARCH
    assert set(services.enabled_workers(research)) == services.RESEARCH
    with pytest.raises(ValueError, match='discovery'):
        services.enabled_workers({**store, 'CARDBOARD_WORKERS': 'discovery'})
    with pytest.raises(ValueError, match='supplier_portal'):
        services.enabled_services({**research, 'CARDBOARD_SERVICES': 'supplier_portal'})


def test_flags_and_cors_defaults():
    assert services.flag('X', environ={}) is True
    assert services.flag('X', environ={'X': '0'}) is False
    assert services.cors_origins({}) == ['http://localhost:3000', 'http://127.0.0.1:3000']
    assert services.cors_origins({'CARDBOARD_CORS_ORIGINS': 'https://a.test, https://b.test'}) == ['https://a.test', 'https://b.test']


def test_migrations_on_missing_database_fail_clearly_not_with_file_not_found(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with pytest.raises(RuntimeError, match='Initialize the existing frontend database'):
        run_migrations()


def test_run_migrations_is_repeatable(database):  # noqa: F811
    run_migrations()
    run_migrations()


@pytest.mark.parametrize(('selected', 'expected'), [('catalog', 'catalog'), ('discovery', 'discovery')])
def test_only_selected_services_expose_routes(selected, expected):
    code = ("from main import app;paths=app.openapi()['paths'];"
            "prefixes=('catalog','discovery','supplier-onboarding','supplier-portal');"
            "print(' '.join(prefix for prefix in prefixes "
            "if any(path.startswith('/api/v1/'+prefix+'/') for path in paths)))")
    out = subprocess.run([sys.executable, '-c', code], cwd=BACKEND, capture_output=True, text=True,
                         env={**os.environ, 'CARDBOARD_SERVICES': selected}, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == expected


def start(monkeypatch, workers, **env):
    monkeypatch.setenv('CARDBOARD_WORKERS', workers)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from main import app
    return app


def test_worker_subset_health_and_dead_worker_readiness(database, monkeypatch):  # noqa: F811
    app = start(monkeypatch, 'catalog')
    with TestClient(app) as client:
        assert client.get('/livez').json() == {'status': 'alive'}
        ready = client.get('/readyz')
        assert ready.status_code == 200 and ready.json()['workers'] == ['catalog']
        assert list(app.state.worker_tasks) == ['catalog']
        assert client.get('/health').json()['discovery_scheduler']['registered'] is False
        app.state.worker_tasks['catalog'].cancel()
        for _ in range(100):
            if app.state.worker_tasks['catalog'].done():
                break
            time.sleep(0.01)
        bad = client.get('/readyz')
        assert bad.status_code == 503 and 'catalog' in bad.json()['problems'][0]
        assert client.get('/livez').status_code == 200


def test_shutdown_survives_a_worker_that_crashed(database, monkeypatch):  # noqa: F811
    import main

    async def crash():
        raise RuntimeError('worker died')

    app = start(monkeypatch, 'catalog,stock')
    recover, _, attribute = main.WORKER_REGISTRY['catalog']
    monkeypatch.setitem(main.WORKER_REGISTRY, 'catalog', (recover, lambda a: asyncio.create_task(crash()), attribute))
    with TestClient(app) as client:
        client.get('/livez')
    assert all(t.done() for t in app.state.worker_tasks.values())


def test_recovery_and_migrations_can_be_switched_off(database, monkeypatch):  # noqa: F811
    import main
    calls = []
    monkeypatch.setattr(main, 'run_migrations', lambda: calls.append('migrate'))
    monkeypatch.setattr(main, 'recover_buyer_rfq', lambda c: calls.append('rfq'))
    _, start_fn, attribute = main.WORKER_REGISTRY['catalog']
    monkeypatch.setitem(main.WORKER_REGISTRY, 'catalog', (lambda: calls.append('recover'), start_fn, attribute))
    app = start(monkeypatch, 'catalog', CARDBOARD_RUN_MIGRATIONS='0', CARDBOARD_RUN_RECOVERY='0')
    with TestClient(app):
        pass
    assert calls == []
    monkeypatch.setenv('CARDBOARD_RUN_MIGRATIONS', '1')
    monkeypatch.setenv('CARDBOARD_RUN_RECOVERY', '1')
    with TestClient(app):
        pass
    assert calls == ['migrate', 'rfq', 'recover']


def test_discovery_job_can_only_be_claimed_once(database, monkeypatch):  # noqa: F811
    from agents.supplier_discovery import workflow, storage
    runs = []

    class FakeGraph:
        async def ainvoke(self, state):
            runs.append(state['job_id'])
            return {}

    monkeypatch.setattr(workflow, 'graph', lambda: FakeGraph())
    with storage.connection() as conn:
        conn.execute("INSERT INTO discovery_jobs(id,trigger_type,actor,status,stage,filters,created_at) VALUES(901,'manual','t','Queued','Queued','{}',?)", (storage.now(),))
    asyncio.run(workflow.run_job(901))
    with storage.connection() as conn:
        conn.execute("UPDATE discovery_jobs SET status='Running' WHERE id=901")
    asyncio.run(workflow.run_job(901))
    assert runs == [901]


def test_qualification_job_can_only_be_claimed_once(database, monkeypatch):  # noqa: F811
    from agents.supplier_qualification import workflow
    from agents.supplier_discovery import storage
    runs = []

    class FakeGraph:
        async def ainvoke(self, state):
            runs.append(state['job']['id'])

    monkeypatch.setattr(workflow, 'graph', lambda: FakeGraph())
    from agents.supplier_qualification.storage import migrate
    migrate()
    with storage.connection() as conn:
        conn.execute("INSERT INTO qualification_jobs(id,kind,status,actor,input,fingerprint,created_at) VALUES(902,'verification','Queued','t','{}','fp902',?)", (storage.now(),))
    asyncio.run(workflow.run_job(902))
    asyncio.run(workflow.run_job(902))
    assert runs == [902]


def test_core_db_reexports():
    from agents.supplier_discovery import storage
    from core import db
    assert storage.connection is db.connection and storage.database_path is db.database_path
    assert storage.now is db.now and storage.database_fingerprint is db.database_fingerprint


def test_fingerprint_uses_deployment_id_when_set(monkeypatch):
    from core import db
    monkeypatch.delenv('TRADE_DEPLOYMENT_ID', raising=False)
    path_based = db.database_fingerprint()
    monkeypatch.setenv('TRADE_DEPLOYMENT_ID', 'Prod-Eu')
    assert db.database_fingerprint() == hashlib.sha256(b'Prod-Eu').hexdigest()
    monkeypatch.setenv('TRADE_DEPLOYMENT_ID', '')
    assert db.database_fingerprint() == path_based


def test_secret_prefers_environment_then_file(monkeypatch):
    from core.settings import secret
    monkeypatch.delenv('CORE_TEST_KEY', raising=False)
    assert secret('CORE_TEST_KEY', {'CORE_TEST_KEY': ' from-file '}) == 'from-file'
    monkeypatch.setenv('CORE_TEST_KEY', 'from-env')
    assert secret('CORE_TEST_KEY', {'CORE_TEST_KEY': 'from-file'}) == 'from-env'
    assert secret('CORE_MISSING', {}) == ''


def test_blank_environment_value_switches_a_key_off(monkeypatch):
    # QA found that a blank env var fell back to the real key in backend/.env (2026-12-01).
    from core.settings import secret, merged_values
    monkeypatch.setenv('CORE_TEST_API_KEY', '')
    assert secret('CORE_TEST_API_KEY', {'CORE_TEST_API_KEY': 'real-key'}) == ''
    assert merged_values({'CORE_TEST_API_KEY': 'real-key'})['CORE_TEST_API_KEY'] == ''


def test_disable_providers_blanks_every_api_key(monkeypatch):
    from core.settings import secret, merged_values
    monkeypatch.setenv('CARDBOARD_DISABLE_PROVIDERS', '1')
    monkeypatch.setenv('GEMINI_API_KEY_1', 'from-env')
    assert secret('GEMINI_API_KEY_1') == ''
    assert secret('SERPAPI_API_KEY', {'SERPAPI_API_KEY': 'real'}) == ''
    assert secret('STOCK_EMAIL_MODE', {'STOCK_EMAIL_MODE': 'mock'}) == 'mock'  # non-key settings still work
    merged = merged_values({'GEMINI_API_KEY_2': 'real', 'QUALIFICATION_ADDITIONAL_AI_ENABLED': 'true'})
    assert merged['GEMINI_API_KEY_2'] == '' and merged['QUALIFICATION_ADDITIONAL_AI_ENABLED'] == 'true'


def test_test_guards_still_block_keys(monkeypatch):
    from agents.supplier_qualification import gemini
    from agents.supplier_discovery import providers
    monkeypatch.setenv('GEMINI_API_KEY_1', 'real-looking')
    assert gemini.credential('supplier') == ''
    assert providers.credential() == ''
