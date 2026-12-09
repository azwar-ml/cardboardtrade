import asyncio
import json
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from agents.buyer_discovery import api,storage,providers,jobs,ai,candidates,geography
from agents.supplier_qualification.models import Evidence

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path))
    with storage.connection() as c:
        c.executescript("CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT);CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER);CREATE TABLE sessions(token TEXT,user_id INTEGER,expires_at TEXT);CREATE TABLE qualification_ai_controls(scope TEXT PRIMARY KEY,payload TEXT,updated_at TEXT);INSERT INTO users VALUES(1,'qa@example.invalid','admin',1);INSERT INTO sessions VALUES('3f3ef786b34d6dd716e1812c8b74a7a0e1f05aa5f3230588f6f5bcd00c6c8392',1,'2099');")
    storage.migrate()
    monkeypatch.setattr(jobs,'usage_status',lambda:{'used':8,'limit':20})
    monkeypatch.setattr(providers,'usage_status',lambda:{'used':8,'limit':20})
    app=FastAPI();app.include_router(api.router);client=TestClient(app);client.cookies.set('cp_session','qa')
    return client

def evidence(text='Acme Foods manufactures food in Lahore. Cartons.'):
    return Evidence(id='page-1',kind='independent',url='https://acme.invalid/',observed_at=storage.now(),text=text,fields={'company':'Acme Foods','website':'https://acme.invalid/','city':'Lahore','country':'United States','products':['cartons'],'email':'sales@acme.invalid'})

def test_buyer_market_includes_uk_and_preserves_outside_market_blocks():
    assert geography.buyer_market('United Kingdom') == (True, '', 'GB')
    assert geography.buyer_market('GB')[0] is True
    assert geography.buyer_market('Pakistan')[0] is False
    assert geography.buyer_market('Canada')[0] is False

@pytest.mark.parametrize(('text','expected'),[
    ('Our startup sources custom cartons in bulk for our product line.', 'Startup bulk buyer'),
    ('Our shops procure cardboard boxes monthly for distribution.', 'Retail bulk buyer'),
    ('Our online store buys packaging in wholesale quantities.', 'Ecommerce bulk buyer'),
])
def test_international_bulk_buyer_segments(text,expected):
    assert candidates.from_evidence(evidence(text),international=True)['buyer_type']==expected

def test_international_shop_without_bulk_evidence_is_not_promoted():
    with pytest.raises(ValueError,match='No packaging trade role'):
        candidates.from_evidence(evidence('Our shop sells shoes to local customers.'),international=True)

def queue():
    with storage.connection() as c:return c.execute('INSERT INTO buyer_discovery_jobs(trigger_type,actor,status,stage,filters,created_at) VALUES(?,?,?,?,?,?)',('test','QA','Queued','Queued','{}',storage.now())).lastrowid

def test_scope_preview_and_invalid_settings(setup,monkeypatch):
    client=setup;monkeypatch.setenv('BUYER_DISCOVERY_LIVE_ENABLED','0')
    p=client.post('/api/v1/buyer-discovery/preview',json={'country':'Pakistan','city':'Lahore','industry':'food manufacturers'}).json()
    assert p['live_enabled'] is False and p['blockers']
    assert 'packaging manufacturer' not in p['queries'][0].split(' -"')[0]  # sellers appear only as exclusions
    assert client.post('/api/v1/buyer-discovery/jobs',json={'mode':'automatic','authorization_confirmed':True}).status_code==403
    assert client.post('/api/v1/buyer-discovery/settings',json={'max_queries':3,'search_budget':1}).status_code==422
    assert client.post('/api/v1/buyer-discovery/settings',json={'allowed_domains':['https://unsafe/path']}).status_code==422
    with storage.connection() as c:assert c.execute('SELECT count(*) FROM buyer_discovery_jobs').fetchone()[0]==0

@pytest.mark.parametrize(('country','allowed'),[
    # D-008/D-038: Gulf (GCC), UK, USA and the EU.
    ('United States',True),('UAE',True),('Saudi Arabia',True),('Qatar',True),('Kuwait',True),('Bahrain',True),('Oman',True),
    ('Germany',True),('Cyprus',True),('Netherlands',True),
    ('UK',True),('United Kingdom',True),('Brazil',False),('Nigeria',False),('Australia',False),('Pakistan',False),('Turkey',False),
    ('Iran',False),('India',False),('Narnia',False),('',False),
])
def test_buyer_market_geography(country,allowed):
    assert geography.buyer_market(country)[0] is allowed

def test_asian_buyer_scope_and_lead_approval_blocked(setup):
    # D-008: the Gulf is now a target market; Pakistan (and other non-target countries) stay blocked.
    response=setup.post('/api/v1/buyer-discovery/preview',json={'country':'Pakistan','industry':'bulk packaging buyers','source_policy':'public'})
    assert any('target markets' in reason for reason in response.json()['blockers'])
    assert not any('target markets' in reason for reason in setup.post('/api/v1/buyer-discovery/preview',json={'country':'UAE','industry':'bulk packaging buyers','source_policy':'public'}).json()['blockers'])
    with storage.connection() as c:
        lead,_=storage.save_lead(c,{'company':'Old Karachi Buyer','website':'https://buyer.invalid/','country':'Pakistan'},'old:buyer','fixture',[])
    assert setup.post(f'/api/v1/buyer-discovery/leads/{lead}/review',json={'action':'approve'}).status_code==422

def test_shared_executor_preserves_fields_metrics_and_idempotency(setup,monkeypatch):
    async def fake(scope,seeds):return {'evidence':[evidence()],'errors':[],'metrics':{'queries':[{'query':'mock query','status':'Completed'}],'pages_attempted':1,'pages_retrieved':1,'provider_requests':0}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{'city':'Lahore','country':'United States'});jobs.run_job(jid,{})
    with storage.connection() as c:
        row=c.execute('SELECT * FROM buyer_discovery_leads').fetchone();assert row['company']=='Acme Foods' and row['email']=='sales@acme.invalid' and row['city']=='Lahore';assert row['status']=='Pending Review'
        assert c.execute('SELECT count(*) FROM buyer_discovery_sources').fetchone()[0]==1
        report=json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports').fetchone()[0]);assert report['pages_retrieved']==1 and report['candidates_examined']==1
    assert setup.get('/api/v1/buyer-discovery/leads/1').json()['sources'][0]['url']=='https://acme.invalid/'
    assert setup.get('/api/v1/buyer-discovery/jobs').json()['items'][0]['report']['accepted_candidates']==1

def test_shared_executor_keeps_duplicate_status(setup,monkeypatch):
    async def fake(scope,seeds):return {'evidence':[evidence()],'errors':[],'metrics':{'pages_attempted':1,'pages_retrieved':1}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    with storage.connection() as c:
        c.execute("INSERT INTO buyers(name) VALUES('Acme Foods')")
    jid=queue();jobs.run_job(jid,{'city':'Lahore','country':'United States'})
    with storage.connection() as c:
        row=c.execute('SELECT status FROM buyer_discovery_leads').fetchone()
        report=json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports WHERE job_id=?',(jid,)).fetchone()[0])
    assert row['status']=='Duplicate'
    assert report['decisions'][0]['decision']=='Duplicate'

def test_supplier_exclusion_and_zero_result_success(setup,monkeypatch):
    async def fake(*args):return {'evidence':[evidence('Acme Foods is a packaging manufacturer in Lahore Pakistan.')],'errors':[],'metrics':{'pages_attempted':1,'pages_retrieved':1}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,{})
    with storage.connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_discovery_leads').fetchone()[0]==0
        assert c.execute('SELECT status FROM buyer_discovery_jobs').fetchone()[0]=='Completed with warnings'

def test_crawlee_limit_source_policy_and_query_budget(setup,monkeypatch):
    calls=[]
    async def search(filters,query_override=None,**kw):calls.append(query_override);return query_override,[{'url':f'https://source{i}.invalid/','title':'Food company','snippet':'food'} for i in range(5)]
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
        for i in range(23):storage.save_lead(c,{'company':f'Fixture {i:02d}','website':f'https://fixture{i}.invalid/','country':'United States'},str(i),'mock',[])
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


# --- Review round 2026-11-29: supplier exclusion, country evidence, lead limit, linked buyer country ---

@pytest.mark.parametrize('text',[
    'We manufacture corrugated boxes and supply wholesale cartons to retail stores.',
    'Manufacturer and distributor of corrugated cartons.',
])
def test_international_box_makers_are_not_buyers(text):
    with pytest.raises(ValueError,match='Packaging supplier/manufacturer'):
        candidates.from_evidence(evidence(text),international=True)

def test_international_retailer_that_mentions_its_supplier_is_still_a_buyer():
    result=candidates.from_evidence(evidence('Our online store buys cardboard boxes from our supplier in bulk.'),international=True)
    assert result['buyer_type']=='Ecommerce bulk buyer'

def named_evidence(company,url,text,country=''):
    return Evidence(id='page-'+company,kind='independent',url=url,observed_at=storage.now(),text=text,fields={'company':company,'website':url,'city':'','country':country,'products':['cartons']})

def run_with(monkeypatch,items,payload):
    async def fake(scope,seeds):return {'evidence':items,'errors':[],'metrics':{'pages_attempted':len(items),'pages_retrieved':len(items)}}
    monkeypatch.setattr(jobs,'execute',fake);monkeypatch.setattr(jobs,'blockers',lambda p:[])
    jid=queue();jobs.run_job(jid,payload)
    with storage.connection() as c:
        report=json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports WHERE job_id=?',(jid,)).fetchone()[0])
        leads=[dict(r) for r in c.execute('SELECT * FROM buyer_discovery_leads')]
    return report,leads

def test_country_falls_back_to_page_text(setup,monkeypatch):
    report,leads=run_with(monkeypatch,[named_evidence('Hamburg Foods','https://hamburg-foods.com/','Hamburg Foods manufactures food in Hamburg, Germany. Cartons.')],{})
    assert [l['country'] for l in leads]==['Germany'] and leads[0]['status']=='Pending Review'

def test_country_falls_back_to_cctld(setup,monkeypatch):
    report,leads=run_with(monkeypatch,[named_evidence('Hamburg Foods','https://hamburg-foods.de/','Hamburg Foods manufactures food. Cartons.')],{})
    assert len(leads)==1 and leads[0]['country']=='Germany'

def test_unknown_geography_is_excluded_never_eligible(setup,monkeypatch):
    report,leads=run_with(monkeypatch,[named_evidence('Nowhere Foods','https://nowhere-foods.com/','Nowhere Foods manufactures food. Cartons.')],{})
    assert leads==[]
    assert report['decisions'][0]['decision']=='Excluded' and 'Unknown geography' in report['decisions'][0]['reason']

def test_conflicting_country_text_is_unknown_not_guessed(setup,monkeypatch):
    report,leads=run_with(monkeypatch,[named_evidence('Mixed Foods','https://mixed-foods.com/','Mixed Foods manufactures food in Germany and France. Cartons.')],{})
    assert leads==[] and 'Unknown geography' in report['decisions'][0]['reason']

def test_asian_page_text_country_is_excluded(setup,monkeypatch):
    report,leads=run_with(monkeypatch,[named_evidence('Lahore Foods','https://lahore-foods.com/','Lahore Foods manufactures food in Pakistan. Cartons.')],{})
    assert leads==[] and 'target markets' in report['decisions'][0]['reason']

@pytest.mark.parametrize('international',[False,True])
def test_lead_limit_applies_in_every_mode(setup,monkeypatch,international):
    names=['Alpha Foods','Bravo Foods','Delta Foods']
    items=[named_evidence(n,f'https://{n.split()[0].lower()}.com/',f'{n} manufactures food in Germany. Our online store buys cardboard boxes in bulk.','Germany') for n in names]
    report,leads=run_with(monkeypatch,items,{'lead_limit':2,'international':international})
    assert len(leads)==2 and report['accepted_candidates']==2

def test_linking_a_lead_to_an_asian_or_unknown_buyer_is_blocked(setup):
    with storage.connection() as c:
        c.execute('ALTER TABLE buyers ADD COLUMN country TEXT')
        c.execute("INSERT INTO buyers(id,name,country) VALUES(1,'Karachi Trading','Pakistan'),(2,'Berlin Trading','Germany'),(3,'No Country Ltd','')")
        lead,_=storage.save_lead(c,{'company':'Berlin Trading Lead','website':'https://berlin.invalid/','country':'Germany'},'t:1','fixture',[])
    url=f'/api/v1/buyer-discovery/leads/{lead}/review'
    for buyer in (1,3):
        response=setup.post(url,json={'action':'approve','linked_buyer_id':buyer})
        assert response.status_code==422 and 'Buyer' in response.json()['detail']
    with storage.connection() as c:assert c.execute('SELECT status,linked_buyer_id FROM buyer_discovery_leads WHERE id=?',(lead,)).fetchone()[:]==('Pending Review',None)
    assert setup.post(url,json={'action':'approve','linked_buyer_id':2}).status_code==200

def test_lead_indexes_exist(setup):
    with storage.connection() as c:
        indexed={r[2] for t in ('buyer_discovery_leads',) for n in [i[1] for i in c.execute(f'PRAGMA index_list({t})')] for r in c.execute(f'PRAGMA index_info({n})')}
    assert {'status','linked_buyer_id'}<=indexed


# Common names and codes buyers actually type. Each must resolve to the right ISO code and M49 region.
COMMON_NAMES=[
 ('Netherlands','NL','Europe'),('The Netherlands','NL','Europe'),('Holland','NL','Europe'),('NLD','NL','Europe'),
 ('United Kingdom','GB','Europe'),('UK','GB','Europe'),('Great Britain','GB','Europe'),('England','GB','Europe'),
 ('Scotland','GB','Europe'),('Wales','GB','Europe'),('Northern Ireland','GB','Europe'),('GBR','GB','Europe'),
 ('USA','US','Americas'),('US','US','Americas'),('U.S.A.','US','Americas'),('United States of America','US','Americas'),('United States','US','Americas'),
 ('Bolivia','BO','Americas'),('Venezuela','VE','Americas'),('Moldova','MD','Europe'),
 ('Ivory Coast','CI','Africa'),("Cote d'Ivoire",'CI','Africa'),("Côte d'Ivoire",'CI','Africa'),('Cote dIvoire','CI','Africa'),
 ('Micronesia','FM','Oceania'),('Macedonia','MK','Europe'),('North Macedonia','MK','Europe'),
 ('Cape Verde','CV','Africa'),('Cabo Verde','CV','Africa'),('Swaziland','SZ','Africa'),('Eswatini','SZ','Africa'),
 ('Russia','RU','Europe'),('Czech Republic','CZ','Europe'),('Czechia','CZ','Europe'),
 ('DRC','CD','Africa'),('DR Congo','CD','Africa'),('Democratic Republic of the Congo','CD','Africa'),('Republic of the Congo','CG','Africa'),
 ('Tanzania','TZ','Africa'),
 # Asia: still blocked, but recognised as Asia (not "unknown")
 ('Taiwan','TW','Asia'),('Hong Kong','HK','Asia'),('Macau','MO','Asia'),('Macao','MO','Asia'),('Laos','LA','Asia'),('Brunei','BN','Asia'),
 ('Palestine','PS','Asia'),('Turkiye','TR','Asia'),('Türkiye','TR','Asia'),('Turkey','TR','Asia'),('Iran','IR','Asia'),('Syria','SY','Asia'),
 ('Vietnam','VN','Asia'),('Viet Nam','VN','Asia'),('South Korea','KR','Asia'),('Korea','KR','Asia'),('North Korea','KP','Asia'),
 ('UAE','AE','Asia'),('ARE','AE','Asia'),
]
@pytest.mark.parametrize(('name','iso','region'),COMMON_NAMES)
def test_common_country_names_resolve_with_region(name,iso,region):
    row=geography.countries().get(geography.normalized(name))
    assert row is not None,name
    assert (row['alpha2'],row['region'])==(iso,region)
    allowed,reason,code=geography.buyer_market(name)
    assert code==iso and 'unknown' not in reason and allowed is (iso in geography.TARGET_MARKETS)

def test_frontend_geography_table_matches_backend():
    import json,re
    from pathlib import Path
    ts=(Path(geography.__file__).parents[3]/'frontend'/'lib'/'trade'/'geography.ts').read_text(encoding='utf-8')
    rows=re.findall(r'^\s*\["([A-Z]{2})", "((?:[^"\\]|\\.)*)", "([A-Za-z]*)"\],?$',ts,re.M)
    backend=json.loads(geography.DATA.read_text(encoding='utf-8'))['countries']
    assert [(r['alpha2'],r['name'],r['region']) for r in backend]==[(a,json.loads('"'+n+'"'),r) for a,n,r in rows]
    block=ts.split('const ALIASES',1)[1].split('};',1)[0]
    aliases=dict(re.findall(r'"([a-z0-9 ]+)": "([A-Z]{2})"',block))
    assert aliases==geography.ALIASES
    block=ts.split('const ALPHA3',1)[1].split('};',1)[0]
    assert dict(re.findall(r'"([a-z0-9]+)": "([A-Z]{2})"',block))==geography.ALPHA3


def test_ambiguous_words_never_infer_a_country():
    # 2026-12-01 review: 'turkey' (poultry), 'Emirates' (airline) and US state 'Georgia' must not decide a buyer's country.
    from agents.buyer_discovery.geography import infer_country, buyer_market
    for text in ('Packaging for turkey and chicken processors', 'Fly Emirates cargo partner',
                 'Warehouse in Atlanta, Georgia', 'Founded by Michael Jordan'):
        assert not infer_country(text, 'https://example.com')
    # explicit country fields still resolve
    assert buyer_market('Georgia')[2] == 'GE' and buyer_market('Turkey')[2] == 'TR'
