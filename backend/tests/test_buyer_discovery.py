import sqlite3
from pathlib import Path

from agents.buyer_discovery import storage


def test_query_and_duplicate_detection_are_provider_independent(tmp_path, monkeypatch):
    db = tmp_path / 'buyer.sqlite'
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript('CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT);')
        for statement in storage.SCHEMA.read_text().split(';'):
            if statement.strip(): conn.execute(statement)
        first, duplicate = storage.save_lead(conn, {'company':'Acme Foods','website':'https://acme.example','city':'Lahore','products':['carton']}, 'seed:1', 'mock', [{'source':'https://acme.example'}])
        second, is_duplicate = storage.save_lead(conn, {'company':'ACME Foods Ltd','website':'https://acme.example/catalog'}, 'seed:2', 'mock', [{'source':'https://acme.example/catalog'}])
        assert first == 1 and duplicate is False
        assert second == 2 and is_duplicate is True
        assert conn.execute("SELECT status FROM buyer_discovery_leads WHERE id=2").fetchone()[0] == 'Duplicate'


def test_stage_two_live_gate_defaults_closed(monkeypatch):
    monkeypatch.delenv('BUYER_DISCOVERY_LIVE_ENABLED', raising=False)
    from agents.buyer_discovery.workflow import live_enabled
    assert live_enabled() is False


def test_bounded_workflow_uses_controlled_provider_mock(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from agents.buyer_discovery import workflow
    async def fake_research(filters, seed_urls=None, search_enabled=False):
        assert search_enabled is False
        return [SimpleNamespace(url='https://buyer.example', text='evidence')], []
    monkeypatch.setattr(workflow, 'research_buyer', fake_research)
    result = asyncio.run(workflow.execute({'industry': 'food'}, ['https://buyer.example']))
    assert result['errors'] == []
    assert result['evidence'][0].url == 'https://buyer.example'
