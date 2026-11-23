"""Offline-only four-agent browser acceptance server; refuses business databases."""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
HTML = '''<html><head><title>QA Lifecycle Packaging</title><script type="application/ld+json">{"@type":"Organization","name":"QA Lifecycle Packaging","address":{"addressLocality":"Lahore"}}</script></head><body>SIMULATED QA ONLY. QA Lifecycle Packaging manufactures corrugated carton boxes in Lahore Pakistan. <a href="mailto:stock@fixture.invalid">Contact</a></body></html>'''
TEXT = 'QA Lifecycle Packaging manufactures corrugated carton boxes in Lahore Pakistan. stock@fixture.invalid. SIMULATED independent directory fixture; not real commercial verification.'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8026)
    args = parser.parse_args()
    directory = args.data_dir.resolve()
    if not directory.name.startswith('.qa-supplier-walkthrough') or not (directory / 'trade.db').is_file():
        raise SystemExit('Only a newly initialized .qa-supplier-final database is allowed')
    sys.path.insert(0, str(ROOT / 'backend'))
    os.environ.update(TRADE_DATA_DIR=str(directory), DISCOVERY_SCHEDULE_SECONDS='0',
        DISCOVERY_SEARCH_PROVIDER='seeds', DISCOVERY_SEED_URLS='https://fixture.invalid/',
        DISCOVERY_ALLOWED_DOMAINS='fixture.invalid', STOCK_EMAIL_MODE='mock',
        STOCK_INBOUND_AUTHORIZED='true', STOCK_WEBHOOK_SECRET='whsec_c3VwcGxpZXItd2Fsa3Rocm91Z2g=', RESEND_API_KEY='re_LOCAL_MOCK_ONLY', STOCK_REPLY_TO='stock@fixture.invalid', STOCK_LIVE_SEND_AUTHORIZATION='',
        DISCOVERY_ADMIN_ORIGINS='http://localhost:3030,http://127.0.0.1:3030')
    import dotenv
    dotenv.load_dotenv = lambda *a, **k: False
    from agents.supplier_discovery import storage as discovery, providers, workflow
    from agents.supplier_qualification import storage as qualification, research, gemini
    from agents.supplier_catalog_intake import storage as catalog
    from agents.supplier_stock_monitor import storage as stock
    from agents.supplier_qualification.models import Evidence
    schema = (ROOT / 'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
    with sqlite3.connect(directory / 'trade.db') as conn:
        conn.executescript(schema)
    discovery.migrate(); qualification.migrate(); catalog.migrate(); stock.migrate()
    with stock.connection() as conn:
        config=json.loads(conn.execute('SELECT payload FROM stock_settings').fetchone()[0])
        config.update(ai_enabled=True, automatic_drafts=False, paused=False)
        conn.execute('UPDATE stock_settings SET payload=?',(json.dumps(config),))
    with discovery.connection() as conn:
        conn.execute('UPDATE discovery_schedule SET enabled=0')
        conn.execute('UPDATE qualification_settings SET auto_enabled=0')
    providers.dotenv_values = lambda *a, **k: {}
    providers.credential = lambda: ''
    gemini.settings = lambda: {'GEMINI_API_KEY_1': 'QA-MOCK-NOT-A-KEY', 'GEMINI_MODEL': 'gemini-3.5-flash-lite', 'QUALIFICATION_ADDITIONAL_AI_ENABLED': 'false', 'STOCK_GEMINI_KEY_NAME':'GEMINI_API_KEY_1', 'STOCK_GEMINI_FREE_TIER_CONFIRMED':'true'}
    async def page(url, allowed, robots):
        if url != 'https://fixture.invalid/':
            raise AssertionError('Only the explicit mock page is permitted')
        return HTML, url
    workflow.permitted_page = page
    async def evidence(*a, **k):
        return [Evidence(id='qa-independent', url='https://directory.fixture.invalid/company', observed_at=discovery.now(), kind='independent', text=TEXT,
                         fields={'company': 'QA Lifecycle Packaging', 'city': 'Lahore'})], []
    research.research = evidence
    class MockModels:
        def list(self):
            return [SimpleNamespace(name='models/gemini-3.5-flash-lite', supported_actions=['generateContent'])]
        def generate_content(self, **kwargs):
            with (directory / 'mock-provider-events.jsonl').open('a') as log:
                log.write(json.dumps({'provider':'Gemini SDK MOCK', 'model':kwargs['model'], 'live_requests':0})+'\n')
            if 'claims' in kwargs['config'].response_json_schema.get('properties', {}):
                payload={'claims':[{'product_ref':'QA-BOARD-1','field':f,'value':v,'quote':'QA-BOARD-1 has available now; the quantity equals 30 piece.','source':0} for f,v in [('quantity','30'),('quantity_unit','piece')]]}
            else:
                payload={'facts':[{'kind':'claim','category':'identity','value':'QA Lifecycle Packaging','evidence_id':'qa-independent','quote':TEXT}]}
            return SimpleNamespace(text=json.dumps(payload),
                usage_metadata=SimpleNamespace(prompt_token_count=100,candidates_token_count=40,thoughts_token_count=0))
    class MockClient:
        def __init__(self, **kwargs): self.models = MockModels()
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def close(self): pass
    from google import genai
    genai.Client = MockClient
    import httpx
    original_client = httpx.Client
    csv = b'SKU,Product name,Category,Quantity,Stock unit,Unit price,Currency,Pricing unit,MOQ,Lead days\nQA-BOARD-1,QA carton reviewed,Shipping Box,100,piece,60,PKR,piece,10,7\n'
    def mock_receiving(request):
        with (directory / 'mock-provider-events.jsonl').open('a') as log:
            log.write(json.dumps({'provider':'Receiving HTTP MOCK','live_requests':0,'host':request.url.host,'path':request.url.path})+'\n')
        if request.url.host == 'api.resend.com' and '/receiving/' in request.url.path:
            if request.url.path.endswith('/attachments'):
                if 'qa-walkthrough-ai' in request.url.path:return httpx.Response(200,json={'data':[],'has_more':False})
                return httpx.Response(200,json={'data':[{'id':'walkthrough-csv','filename':'walkthrough-stock.csv','size':len(csv),'content_disposition':'attachment','download_url':'https://inbound-cdn.resend.com/qa/stock.csv','expires_at':'2099-01-01T00:00:00Z'}],'has_more':False})
            with stock.connection() as conn:
                row=conn.execute('SELECT * FROM stock_requests WHERE vendor_id=32 ORDER BY created_at DESC LIMIT 1').fetchone()
            if row is None: raise AssertionError('Synthetic request required')
            return httpx.Response(200,json={'from':'stock@fixture.invalid','to':['stock@fixture.invalid'],'text':('QA-BOARD-1 has available now; the quantity equals 30 piece.' if 'qa-walkthrough-ai' in request.url.path else 'QA-BOARD-1 has available now; the quantity equals 100 piece.'),'subject':'SIMULATED signed supplier reply','created_at':stock.now(),'headers':{'x-cardboard-thread':row['thread_token']},'authentication':{'spf':'pass','dkim':'pass','dmarc':'pass'}})
        if request.url.host == 'inbound-cdn.resend.com':
            assert 'authorization' not in request.headers
            return httpx.Response(200,content=csv)
        raise AssertionError('Offline mock transport prohibits this URL')
    httpx.Client=lambda **kwargs:original_client(transport=httpx.MockTransport(mock_receiving),**kwargs)
    # A hard guard makes accidental outbound HTTP fail before network access.
    import httpx
    original_async, original_sync = httpx.AsyncClient.send, original_client.send
    def guard(client, request):
        if request.url.host not in ('127.0.0.1', 'localhost', 'testserver') and not isinstance(client._transport,httpx.MockTransport):
            with (directory / 'blocked-network.jsonl').open('a') as log:
                log.write(json.dumps({'host':request.url.host})+'\n')
            raise AssertionError('Offline QA forbids all external HTTP')
    async def async_send(client, request, **kwargs):
        guard(client, request)
        return await original_async(client, request, **kwargs)
    def sync_send(client, request, **kwargs):
        guard(client, request)
        return original_sync(client, request, **kwargs)
    httpx.AsyncClient.send, original_client.send = async_send, sync_send
    from main import app
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False)


if __name__ == '__main__': main()

