import asyncio
import json
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from agents.buyer_discovery import api,storage,providers,jobs,ai
from agents.supplier_qualification.models import Evidence

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path))
    with storage.connection() as c:
        c.executescript("CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT);CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER);CREATE TABLE sessions(token TEXT,user_id INTEGER,expires_at TEXT);CREATE TABLE qualification_ai_controls(scope TEXT PRIMARY KEY,payload TEXT,updated_at TEXT);INSERT INTO users VALUES(1,'qa@example.invalid','admin',1);INSERT INTO sessions VALUES('qa',1,'2099');")
    storage.migrate()
    monkeypatch.setattr(jobs,'usage_status',lambda:{'used':8,'limit':20})
    monkeypatch.setattr(providers,'usage_status',lambda:{'used':8,'limit':20})
    app=FastAPI();app.include_router(api.router);client=TestClient(app);client.cookies.set('cp_session','qa')
    return client

def evidence(text='Acme Foods manufactures food in Lahore Pakistan. Cartons.'):
    return Evidence(id='page-1',kind='independent',url='https://acme.invalid/',observed_at=storage.now(),text=text,fields={'company':'Acme Foods','website':'https://acme.invalid/','city':'Lahore','country':'Pakistan','products':['cartons'],'email':'sales@acme.invalid'})

def queue():
    with storage.connection() as c:return c.execute('INSERT INTO buyer_discovery_jobs(trigger_type,actor,status,stage,filters,created_at) VALUES(?,?,?,?,?,?)',('test','QA','Queued','Queued','{}',storage.now())).lastrowid

def test_scope_preview_and_invalid_settings(setup,monkeypatch):
    client=setup;monkeypatch.setenv('BUYER_DISCOVERY_LIVE_ENABLED','0')
    p=client.post('/api/v1/buyer-discovery/preview',json={'country':'Pakistan','city':'Lahore','industry':'food manufacturers'}).json()
    assert p['live_enabled'] is False and p['blockers']
    assert 'packaging manufacturer' not in p['queries'][0]
    assert client.post('/api/v1/buyer-discovery/jobs',json={'mode':'automatic','authorization_confirmed':True}).status_code==403
    assert client.post('/api/v1/buyer-discovery/settings',json={'max_queries':3,'search_budget':1}).status_code==422
    assert client.post('/api/v1/buyer-discovery/settings',json={'allowed_domains':['https://unsafe/path']}).status_code==422
    with storage.connection() as c:assert c.execute('SELECT count(*) FROM buyer_discovery_jobs').fetchone()[0]==0

def test_shared_executor_preserves_fields_metrics_and_idempotency(setup,monkeypatch):
    async def fake(scope,seeds):return {'evidence':[evidence()],'errors':[],'metrics':{'queries':[{'query':'mock query','status':'Completed'}],'pages_attempted':1,'pages_retrieved':1,'provider_requests':0}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{'city':'Lahore','country':'Pakistan'});jobs.run_job(jid,{})
    with storage.connection() as c:
        row=c.execute('SELECT * FROM buyer_discovery_leads').fetchone();assert row['company']=='Acme Foods' and row['email']=='sales@acme.invalid' and row['city']=='Lahore';assert row['status']=='Pending Review'
        assert c.execute('SELECT count(*) FROM buyer_discovery_sources').fetchone()[0]==1
        report=json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports').fetchone()[0]);assert report['pages_retrieved']==1 and report['candidates_examined']==1
    assert setup.get('/api/v1/buyer-discovery/leads/1').json()['sources'][0]['url']=='https://acme.invalid/'
    assert setup.get('/api/v1/buyer-discovery/jobs').json()['items'][0]['report']['accepted_candidates']==1

def test_supplier_exclusion_and_zero_result_success(setup,monkeypatch):
    async def fake(*args):return {'evidence':[evidence('Acme Foods is a packaging manufacturer in Lahore Pakistan.')],'errors':[],'metrics':{'pages_attempted':1,'pages_retrieved':1}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{})
    with storage.connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_discovery_leads').fetchone()[0]==0
        assert c.execute('SELECT status FROM buyer_discovery_jobs').fetchone()[0]=='Completed with warnings'

def test_crawlee_limit_source_policy_and_query_budget(setup,monkeypatch):
    calls=[]
    async def search(filters,query_override=None):calls.append(query_override);return query_override,[{'url':f'https://source{i}.invalid/','title':'Food company','snippet':'food'} for i in range(5)]
    async def page(url,allowed,robots):
        assert allowed is None
        return '<html><title>Acme Foods</title><body>Acme Foods manufactures food in Lahore Pakistan cartons</body></html>',url
    monkeypatch.setattr(providers,'duckduckgo_search',search);monkeypatch.setattr(providers,'permitted_page',page)
    values,errors,metrics=asyncio.run(providers.research_buyer({'max_queries':2,'max_pages':2,'source_policy':'public'},search_enabled=True))
    assert len(calls)==2 and metrics['pages_attempted']==2 and metrics['pages_retrieved']==2 and not errors
    assert len([v for v in values if v.kind!='search'])==2

def test_mock_gemini_separate_facts_inferences_and_gate(setup,monkeypatch):
    monkeypatch.setenv('BUYER_DISCOVERY_AI_AUTHORIZED','0');assert ai.enrich(1,[evidence()])['status']=='Disabled'
    monkeypatch.setenv('BUYER_DISCOVERY_AI_AUTHORIZED','1');monkeypatch.setattr(ai.provider,'credential',lambda w:'mock');monkeypatch.setattr(ai.provider,'quota_reason',lambda c:None);monkeypatch.setattr(ai.provider,'resolve_model',lambda *a:'mock-model');monkeypatch.setattr(ai.provider,'generation_config',lambda *a:{})
    class Client:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        models=SimpleNamespace(generate_content=lambda **kw:SimpleNamespace(text=json.dumps({'facts':[{'source_id':'page-1','quote':'Acme Foods manufactures food','interpretation':'Acme Foods'}],'inferred_interests':[{'source_id':'page-1','quote':'Cartons.','interpretation':'Potential packaging interest, no demand proven'}],'ambiguities':['No purchasing evidence']})))
    monkeypatch.setattr(ai.provider,'client',lambda *a:Client())
    jid=queue();result=ai.enrich(jid,[evidence()]);assert result['status']=='Available' and result['analysis']['inferred_interests']
    assert ai.enrich(jid,[evidence()])['status']=='Skipped'

def test_failure_is_transparent_and_ai_remains_optional(setup,monkeypatch):
    async def fake(*args):return {'evidence':[],'errors':['Provider unavailable'],'metrics':{'queries':[{'query':'q','status':'Failed'}],'pages_attempted':0,'pages_retrieved':0}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{})
    with storage.connection() as c:assert c.execute('SELECT status FROM buyer_discovery_jobs').fetchone()[0]=='Failed'

def test_lead_filter_sort_pagination_and_stale_review(setup):
    with storage.connection() as c:
        for i in range(23):storage.save_lead(c,{'company':f'Fixture {i:02d}','website':f'https://fixture{i}.invalid/'},str(i),'mock',[])
    response=setup.get('/api/v1/buyer-discovery/leads?page=2&sort=company').json();assert response['total']==23 and len(response['items'])==3
    lead=setup.get('/api/v1/buyer-discovery/leads/1').json()['lead']
    assert setup.post('/api/v1/buyer-discovery/leads/1/review',json={'action':'approve','expected_updated_at':'stale'}).status_code==409
    assert setup.post('/api/v1/buyer-discovery/leads/1/review',json={'action':'reject','linked_buyer_id':1}).status_code==422
    assert setup.get('/api/v1/buyer-discovery/leads?q=Fixture%2000').json()['total']==1

def test_target_industry_mismatch_excluded(setup,monkeypatch):
    async def fake(*args):return {'evidence':[evidence()],'errors':[],'metrics':{'pages_retrieved':1}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{'industry':'pharmaceutical manufacturers'})
    with storage.connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_discovery_leads').fetchone()[0]==0
        report=json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports').fetchone()[0]);assert 'industry' in report['decisions'][0]['reason']
