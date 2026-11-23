"""Disposable seller intake test: all search/provider HTTP is forbidden."""
import os
from pathlib import Path
import sqlite3
import sys

root = Path(__file__).resolve().parents[2]
directory = root / '.tmp/.qa-seller-form-focused'
assert directory.name.startswith('.qa-') and (directory / 'trade.db').is_file()
os.environ.update(TRADE_DATA_DIR=str(directory), SERPAPI_API_KEY='', DISCOVERY_TEST_MODE='1',
                  DISCOVERY_SCHEDULE_SECONDS='0', DISCOVERY_SEED_URLS='',
                  DISCOVERY_ADMIN_ORIGINS='http://localhost:3003,http://127.0.0.1:3003')
sys.path.insert(0, str(root / 'backend'))
schema = (root / 'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
with sqlite3.connect(directory / 'trade.db') as conn:
    conn.executescript(schema)
from agents.supplier_discovery import providers
providers.credential = lambda: ''

async def forbidden_provider(*args, **kwargs):
    raise AssertionError('No DuckDuckGo, SerpApi or account HTTP allowed in this seller-form test')

providers.safe_get = forbidden_provider
from main import app
import uvicorn
uvicorn.run(app, host='127.0.0.1', port=8003)
