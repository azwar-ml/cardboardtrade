import asyncio,json,datetime as dt,sqlite3,copy
from pathlib import Path
from decimal import Decimal
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from agents.supplier_discovery.storage import connection,now,migrate as discovery
from agents.supplier_qualification.storage import migrate as qualification
from agents.supplier_catalog_intake.storage import migrate as catalog
from agents.supplier_stock_monitor.storage import migrate as stock
from buyer_foundation.storage import migrate as foundation
from agents.buyer_discovery.storage import migrate as buyer_discovery
from agents.buyer_rfq.storage import migrate as rfq,intake_enquiry,extract_and_persist
from agents.buyer_intent.storage import migrate as intent
from agents.buyer_matching import storage,inventory,normalization as norm,engine,service,api,ai
from agents.buyer_matching.models import Requirement,Settings

def setup(directory):
    schema=(Path(__file__).resolve().parents[2]/'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
    with connection() as c:
        c.executescript(schema);c.execute("INSERT OR IGNORE INTO settings VALUES('seeded','2')")
        c.execute("INSERT OR IGNORE INTO users(id,name,email,initials,role,password_hash) VALUES(1,'Match QA Admin','match@example.invalid','QA','admin','disabled'),(2,'Match Sales','owner@example.invalid','OW','sales','disabled'),(3,'Other Sales','other@example.invalid','OT','sales','disabled')")
        c.execute("INSERT OR IGNORE INTO sessions VALUES('b228429353490eaa7b12ddd177e5021bc4713cc92130ce9cf2c82a36491cd1d8',1,'2099-01-01'),('9930e501f53c6d03b55945a3bb710ae5523e1627cd7d66f3d42209dc9a2788d9',2,'2099-01-01'),('019da938939337e9750555ce84ec20ba86c3222dcc7e056bee27863dcd7c35bd',3,'2099-01-01')")
        c.execute("INSERT OR IGNORE INTO buyers(id,name,country,am_user_id,is_demo) VALUES(1,'QA Sourcing Buyer','Germany',2,0),(4,'QA Karachi Buyer','Pakistan',2,0),(5,'QA Unknown Buyer','',2,0)")
        if not c.execute('SELECT 1 FROM contacts WHERE buyer_id=1').fetchone():c.execute("INSERT INTO contacts(buyer_id,name,email) VALUES(1,'QA Contact','buyer@example.invalid')")
    discovery();qualification();catalog();stock();foundation(connection);buyer_discovery(connection);rfq(connection);intent();storage.migrate()

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path));monkeypatch.setenv('BUYER_MATCH_AI_AUTHORIZED','0');setup(tmp_path)
    app=FastAPI();app.include_router(api.router);cl=TestClient(app);cl.cookies.set('cp_session','match-admin');return cl

def req(**kwargs):
    data={'buyer_id':1,'product':'Corrugated cartons','material':'corrugated cardboard','grade':'A','gsm':'300','dimensions':'10 x 20 cm','quantity':'1000','unit':'pcs','delivery_location':'Hamburg, Germany','delivery_date':'2099-01-01','evidence':[{'source':'qa-authorized','quote':'Explicit synthetic buyer requirements'}]};data.update(kwargs);return Requirement(**data)

def offer(**kwargs):
    d={'catalog_id':1,'vendor_id':1,'supplier':'QA Supplier','product':'Corrugated cartons','material':'corrugated board','grade':'A','gsm':'300','dimensions_mm':['100','200'],'quantity':'1000','unit':'pcs','moq':'100','lead_days':2,'location':'Lahore','valid_until':'2099-01-01','price':'50','currency':'PKR','price_unit':'piece','blocked':[],'uncertain':[],'freshness':{'state':'Fresh'},'verified':True};d.update(kwargs);return d

def seed_offer(id=1,qty=600):
    with connection() as c:
        c.execute("INSERT OR IGNORE INTO vendors(id,code,name,status) VALUES(?,?,?,'active')",(id,'QA-'+str(id),'QA Verified Supplier '+str(id)))
        c.execute("INSERT OR IGNORE INTO discovery_leads(id,company,name_key,country,linked_vendor_id,source_type,discovered_at,updated_at) VALUES(?,?,?,'Pakistan',?,'Website Submission',?,?)",(id,'QA Verified Supplier '+str(id),'qasupplier'+str(id),id,now(),now()))
        if not c.execute('SELECT 1 FROM qualification_jobs WHERE lead_id=?',(id,)).fetchone():c.execute("INSERT INTO qualification_jobs(lead_id,kind,status,actor,input,fingerprint,created_at,report,review_status) VALUES(?,'verification','Completed','QA','{}',?,?,?,'Reviewed')",(id,'identity'+str(id),now(),json.dumps({'findings':[{'category':'identity','result':'Supported'}]})))
        c.execute('INSERT OR IGNORE INTO stock_policies(vendor_id,enabled,updated_at) VALUES(?,1,?)',(id,now()))
        job='catalog'+str(id);c.execute("INSERT OR IGNORE INTO catalog_jobs(id,vendor_id,fingerprint,name,kind,status,created_by,created_at,updated_at) VALUES(?,?,?,'qa-catalog.csv','csv','Published',1,?,?)",(job,id,job,now(),now()))
        data={'name':'Corrugated cartons','line':'Shipping Box','board':'corrugated board','grade':'A','gsm':'300','length_mm':'100','width_mm':'200','qty':qty,'moq':100,'lead_days':2,'price':'50','currency':'PKR','price_unit':'piece','availability':'Supplier reported stock','valid_until':'2099-01-01','observed_at':now(),'location':'Lahore'}
        source={'demo':False,'content_sha256':'synthetic-controlled-hash-'+str(id),'document':'qa-catalog.csv','row':1,'job_id':job,'row_id':id}
        c.execute("INSERT OR IGNORE INTO catalog_rows(id,job_id,ordinal,source,raw,data,identity,status) VALUES(?,?,1,?,'{}',?,?,'Published')",(id,job,storage.dump(source),storage.dump(data),'sku'+str(id)))
        c.execute('INSERT OR IGNORE INTO catalog_products(id,vendor_id,identity,data,source,row_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(id,id,'sku'+str(id),storage.dump(data),storage.dump(source),id,now(),now()))
        c.execute('UPDATE catalog_rows SET published_id=? WHERE id=?',(id,id))
        if not c.execute("SELECT 1 FROM catalog_audit WHERE row_id=? AND action='Published'",(id,)).fetchone():c.execute("INSERT INTO catalog_audit(job_id,row_id,user_id,action,detail,created_at) VALUES(?,?,1,'Published','{}',?)",(job,id,now()))
        c.execute("INSERT OR IGNORE INTO stock_messages(id,vendor_id,direction,sender,recipient,subject,body,source_id,status,created_at,source_at,simulated) VALUES(?,?,'incoming','supplier@example.invalid','admin@example.invalid','QA authorized stock confirmation','Confirmed available quantity with source price',?,'Processed',?,?,0)",(id,id,'qa-confirmation-'+str(id),now(),now()))
        extra={'availability':'Confirmed','quantity':str(qty),'quantity_unit':'piece','price_confirmed_at':now()}
        c.execute('INSERT OR IGNORE INTO stock_watch(id,vendor_id,catalog_id,last_confirmed_at,source_message_id,base_version,details) VALUES(?,?,?,?,?,?,?)',(id,id,id,now(),id,storage.dump(data),storage.dump(extra)))
        c.execute("INSERT OR IGNORE INTO stock_proposals(id,message_id,watch_id,product_ref,before_data,proposed,evidence,warnings,errors,changes,baseline,status) VALUES(?,?,?,?,'{}','{}','[]','[]','[]','[]','qa-reviewed','Approved')",(id,id,id,'SKU'+str(id)))

def create_requirement(client,**kwargs):
    r=client.post('/api/v1/buyer-matching/requirements/manual',json=req(**kwargs).model_dump(mode='json'));assert r.status_code==200,r.text;id=r.json()['id']
    r=client.post(f'/api/v1/buyer-matching/requirements/{id}/review',json={'action':'Approve','reason':'Authorized source confirmed','version':0});assert r.status_code==200,r.text;return id
def run_job(client,id):
    r=client.post('/api/v1/buyer-matching/run',json={'requirement_ids':[id]});assert r.status_code==202,r.text
    j=client.get('/api/v1/buyer-matching/jobs/'+str(r.json()['jobs'][0]['id']));assert j.status_code==200,j.text;assert j.json()['status']=='Completed',j.text;return j.json()

@pytest.mark.parametrize('material,status',[('corrugated board','Exact Compatible'),('kraft','Requires Clarification'),(None,'Requires Clarification')])
def test_material_hard_constraints(material,status):
    c=engine.evaluate(norm.normalize(req()),offer(material=material),Settings());assert c['status']==status
@pytest.mark.parametrize('gsm,tolerance,status',[('300',None,'Exact Compatible'),('305','5','Within Explicit Tolerance'),('305.001','5','Incompatible'),(None,'5','Requires Clarification')])
def test_gsm_boundary(gsm,tolerance,status):assert engine.evaluate(norm.normalize(req(gsm_tolerance=tolerance)),offer(gsm=gsm),Settings())['status']==status
@pytest.mark.parametrize('text,expected',[('10 x 20 cm',['100','200']),('1 x 2 inches',['25.4','50.8']),('100 x 200 x 50 mm',['100','200','50'])])
def test_dimension_normalization(text,expected):assert [str(n) for n in norm.dimensions(text)]==expected
@pytest.mark.parametrize('amount,unit,value,base',[('1.123456','tonnes','1123.456000','kg'),('1000','pieces','1000','pcs'),('10','sheets','10','sheets')])
def test_quantity_normalization(amount,unit,value,base):assert norm.quantity(amount,unit)==(Decimal(value),base)
@pytest.mark.parametrize('value,unit',[('NaN','pcs'),('-1','kg'),('1.5','pieces'),('1','pallets')])
def test_invalid_units(value,unit):
    with pytest.raises(ValueError):norm.quantity(value,unit)

def test_partial_moq_lead_and_unit_constraints():
    r=norm.normalize(req());c=engine.evaluate(r,offer(quantity='600'),Settings());assert c['status']=='Partial Quantity'
    assert engine.evaluate(r,offer(moq=1001),Settings())['status']=='Incompatible'
    assert engine.evaluate(r,offer(unit='kg'),Settings())['status']=='Incompatible'
    assert engine.evaluate(r,offer(lead_days=None),Settings())['status']=='Requires Clarification'
    a=engine.evaluate(r,offer(quantity='600'),Settings());a['id']=1;b=engine.evaluate(r,offer(catalog_id=2,quantity='600',moq=500),Settings());b['id']=2
    plan=engine.allocate(r,[a,b]);assert plan.complete and [a.quantity for a in plan.allocations]==['500','500'] and not plan.reserved
    with pytest.raises(ValueError):engine.allocate(r,[a,a])
    b['offer']['currency']='USD'
    with pytest.raises(ValueError):engine.allocate(r,[a,b])
    b['offer']['currency']='PKR';b['offer']['grade']='B'
    with pytest.raises(ValueError):engine.allocate(r,[a,b])

def test_budget_without_fx_and_incompatible_price_units():
    r=norm.normalize(req(budget=100000,currency='USD'))
    c=engine.evaluate(r,offer(),Settings());assert 'Requires' in c['status'] and any('FX' in s for s in c['uncertain_fields'])
    c=engine.evaluate(norm.normalize(req()),offer(price_unit='kg'),Settings());assert not c['price_comparable']

def test_inventory_eligibility_demo_publication_expiry_staleness_and_supplier(client):
    seed_offer()
    with connection() as c:
        o=inventory.offers(c,Settings())[0];assert o['verified'],o
        c.execute("UPDATE catalog_products SET source=json_set(source,'$.demo',json('true')) WHERE id=1")
    with connection() as c:assert not inventory.offers(c,Settings())[0]['verified']
    with connection() as c:c.execute("UPDATE catalog_products SET source=json_set(source,'$.demo',json('false')) WHERE id=1");c.execute("UPDATE catalog_rows SET status='Approved'")
    with connection() as c:assert any('provenance' in s for s in inventory.offers(c,Settings())[0]['blocked'])
    with connection() as c:c.execute("UPDATE catalog_rows SET status='Published'");c.execute("UPDATE vendors SET status='prospect'")
    with connection() as c:assert inventory.offers(c,Settings())[0]['blocked']
    with connection() as c:c.execute("UPDATE vendors SET status='active'");c.execute("UPDATE stock_watch SET last_confirmed_at='2001-01-01'")
    with connection() as c:assert not inventory.offers(c,Settings())[0]['verified']
    with connection() as c:
        o=inventory.offers(c,Settings(),dt.datetime(2100,1,1,tzinfo=dt.timezone.utc))[0];assert 'Offer expired' in o['blocked']

def test_full_match_plan_review_invalidation_and_persistence(client):
    seed_offer(1);seed_offer(2);id=create_requirement(client);j=run_job(client,id);assert j['result']['code']=='MATCHES_FOUND';assert all(c['status']=='Partial Quantity' for c in j['candidates'])
    assert run_job(client,id)['id']==j['id']
    assert j['candidates'][0]['offer']['price'] is not None
    client.cookies.set('cp_session','match-owner')
    response = client.get(f"/api/v1/buyer-matching/jobs/{j['id']}")
    assert response.status_code == 200, response.text
    for candidate in response.json()['candidates']:
        assert candidate['unit_price'] is None and candidate['price_comparison'] == 'Finance review required'
        assert not {'price', 'currency', 'source', 'original'} & candidate['offer'].keys()
        assert all('price' not in factor['reason'].lower() for factor in candidate['ranking_reasons'])
    client.cookies.set('cp_session','match-admin')
    request = {'job_id':j['id'],'candidate_ids':[d['id'] for d in j['candidates']],'reason':'Two verified suppliers provide full coverage'}
    r=client.post('/api/v1/buyer-matching/shortlists',json=request);assert r.status_code==200,r.text;sl=r.json();assert sl['payload']['complete']
    activity = client.get('/api/v1/buyer-matching/activity').json()
    replay = client.post('/api/v1/buyer-matching/shortlists', json=request)
    assert replay.status_code == 200
    assert replay.json()['id'] == sl['id']
    assert client.get('/api/v1/buyer-matching/activity').json() == activity
    review={'action':'Approve','version':0,'reason':'Coverage and constraints verified'}
    assert client.post(f"/api/v1/buyer-matching/shortlists/{sl['id']}/review",json=review).status_code==409
    cfg=client.get('/api/v1/buyer-matching/settings').json()['settings'];cfg['ranking_approved']=True;client.post('/api/v1/buyer-matching/settings',json=cfg)
    assert client.post(f"/api/v1/buyer-matching/shortlists/{sl['id']}/review",json=review).status_code==409
    j=run_job(client,id);sl=client.post('/api/v1/buyer-matching/shortlists',json={'job_id':j['id'],'candidate_ids':[d['id'] for d in j['candidates']],'reason':'New policy reviewed'}).json()
    response=client.post(f"/api/v1/buyer-matching/shortlists/{sl['id']}/review",json=review);assert response.status_code==200,response.text;assert response.json()['status']=='Approved'
    assert client.post(f"/api/v1/buyer-matching/shortlists/{sl['id']}/review",json=review).status_code==409
    with connection() as c:c.execute("UPDATE stock_watch SET details=json_set(details,'$.quantity','200') WHERE id=1")
    service.synchronize();assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).json()['stale']
    with connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_match_invalidations').fetchone()[0]>=1
        assert c.execute('SELECT count(*) FROM buyer_match_shortlists').fetchone()[0]==2
        with pytest.raises(sqlite3.IntegrityError):c.execute("UPDATE buyer_match_candidates SET payload='{}'")
    assert client.get('/api/v1/buyer-matching/activity').json()['items']


def test_inventory_rejects_cross_supplier_sources_and_quarantine(client):
    seed_offer(1)
    seed_offer(2)
    with connection() as c:
        c.execute("UPDATE catalog_jobs SET vendor_id=2 WHERE id='catalog1'")
        assert not inventory.offers(c, Settings())[0]['verified']
        c.execute("UPDATE catalog_jobs SET vendor_id=1 WHERE id='catalog1'")
        c.execute("UPDATE stock_messages SET vendor_id=2 WHERE id=1")
        assert not inventory.offers(c, Settings())[0]['verified']
        c.execute("UPDATE stock_messages SET vendor_id=1,status='Quarantined' WHERE id=1")
        assert not inventory.offers(c, Settings())[0]['verified']

def test_authorization_and_zero_inventory(client):
    id=create_requirement(client);j=run_job(client,id);assert j['result']['code']=='NO_VERIFIED_INVENTORY'
    client.cookies.set('cp_session','match-owner');assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).status_code==200;assert client.post('/api/v1/buyer-matching/settings',json={}).status_code==403
    client.cookies.set('cp_session','match-other');assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).status_code==403;assert client.get('/api/v1/buyer-matching/requirements').json()['items']==[]
    client.cookies.clear();assert client.get('/api/v1/buyer-matching/summary').status_code==401

def test_restart_retries_and_ai_gate(client,monkeypatch):
    id=create_requirement(client);j=service.enqueue(id,{'id':1,'role':'admin'},True)
    monkeypatch.setattr(ai.provider,'client',lambda *_:pytest.fail('No live AI allowed'))
    with connection() as c:c.execute("UPDATE buyer_match_jobs SET status='Running',attempt=1 WHERE id=?",(j['id'],))
    service.recover();service.recover()
    r=client.post(f"/api/v1/buyer-matching/jobs/{j['id']}/retry");assert r.status_code==200,r.text
    d=client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).json();assert d['status']=='Completed' and 'Disabled' in d['ai_status']
    with connection() as c:c.execute("UPDATE buyer_match_jobs SET status='Failed' WHERE id=?",(j['id'],))
    assert client.post(f"/api/v1/buyer-matching/jobs/{j['id']}/retry").status_code==409

@pytest.mark.parametrize('failure',[False,True,'bad'])
def test_mock_ai_explanations_do_not_override_constraints(client,monkeypatch,failure):
    from contextlib import contextmanager
    from types import SimpleNamespace
    id=create_requirement(client);j=service.enqueue(id,{'id':1,'role':'admin'},True);calls=[]
    @contextmanager
    def fake_client(_):
        def generate(**kwargs):
            calls.append(kwargs)
            if failure is True:raise ValueError('Controlled provider failure')
            return SimpleNamespace(text=json.dumps({'fact_ids':[999] if failure=='bad' else [0],'clarification_ids':[]}))
        yield SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    monkeypatch.setenv('BUYER_MATCH_AI_AUTHORIZED','1');monkeypatch.setattr(ai,'configured',lambda:True);monkeypatch.setattr(ai.provider,'client',fake_client);monkeypatch.setattr(ai.provider,'resolve_model',lambda *_:'mock-model');monkeypatch.setattr(ai.provider,'quota_reason',lambda _:None);monkeypatch.setattr(ai.provider,'provider_failure',lambda *args:('Controlled failure',False))
    candidate=engine.evaluate(norm.normalize(req()),offer(material='duplex board'),Settings());result=ai.explain(j['id'],[candidate],True)
    assert candidate['status']=='Incompatible' and len(calls)==1
    assert ('fallback' in result['status'])==bool(failure)

def test_rfq_import_corrections_and_lifecycle_invalidation(client):
    seed_offer(1,2000)
    r=intake_enquiry(connection,{'id':'QA-RFQ-MATCH','company':'QA Sourcing Buyer','email':'buyer@example.invalid','message':'Formal RFQ for cartons','attachments':[]})
    extract_and_persist(connection,r['id'],'rfq.csv',b'Product,Material,GSM,Dimensions,Quantity,Unit\nCarton,corrugated,300,10 x 20 cm,1000,pcs\n')
    with connection() as c:
        extraction=c.execute('SELECT * FROM buyer_rfq_extractions WHERE rfq_id=?',(r['id'],)).fetchone();draft=json.loads(extraction['draft_json']);draft.update(delivery_location='Hamburg, Germany',required_delivery_date='2099-01-01',missing_fields=[])
        c.execute('INSERT INTO buyer_rfq_revisions(extraction_id,version,draft_json,note,actor_id,created_at) VALUES(?,1,?,?,1,?)',(extraction['id'],json.dumps(draft),'QA authorized correction',now()))
        c.execute("UPDATE buyer_rfq_extractions SET status='Approved' WHERE id=?",(extraction['id'],));c.execute("INSERT INTO buyer_rfq_workflow(rfq_id,state,buyer_id) VALUES(?,'Ready for Matching',1)",(r['id'],))
    response=client.post('/api/v1/buyer-matching/requirements/import',json={'source_type':'rfq','source_id':r['id']});assert response.status_code==200,response.text
    id=response.json()['items'][0]['id'];j=run_job(client,id);assert j['candidates'][0]['status']=='Exact Compatible'
    with connection() as c:c.execute("UPDATE buyer_rfq_workflow SET state='Under Review',version=version+1 WHERE rfq_id=?",(r['id'],))
    service.synchronize();assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).json()['stale']
    assert client.post('/api/v1/buyer-matching/run',json={'requirement_ids':[id]}).status_code==409

def test_intent_handoff_and_enquiry_integration(client):
    from agents.buyer_intent import service as intent_service
    with connection() as c:c.execute("INSERT INTO enquiries(id,received_at,subject,first_name,last_name,email,company,country,message) VALUES('E1',?,'Buying request','QA','Buyer','buyer@example.invalid','QA Sourcing Buyer','Pakistan','Please quote 1000 boxes corrugated 300 gsm 10 x 20 mm; delivery location Lahore; delivery date 2099-01-01')",(now(),))
    job=intent_service.enqueue('enquiry','E1',{'id':1,'role':'admin'});intent_service.run(job['id'])
    with connection() as c:
        a=c.execute('SELECT * FROM buyer_intent_assessments').fetchone();c.execute("INSERT INTO buyer_intent_reviews(assessment_id,action,reason,actor_id,created_at) VALUES(?,'Approved','QA explicit requirements',1,?)",(a['id'],now()))
    r=client.post('/api/v1/buyer-matching/requirements/import',json={'source_type':'intent','source_id':str(a['id'])});assert r.status_code==200,r.text;assert r.json()['items'][0]['status']=='Approved'
    r=client.post('/api/v1/buyer-matching/requirements/import',json={'source_type':'enquiry','source_id':'E1'});assert r.status_code==200,r.text;assert r.json()['items'][0]['status']=='Needs Review'
    with connection() as c:c.execute("UPDATE enquiries SET message='Buyer requirements changed' WHERE id='E1'")
    assert client.post('/api/v1/buyer-matching/requirements/import',json={'source_type':'intent','source_id':str(a['id'])}).status_code==409

def test_product_form_expiry_and_fuzzy_safety():
    r=norm.normalize(req());assert engine.evaluate(r,offer(product='Corrugated sheets'),Settings())['status']=='Incompatible'
    assert engine.evaluate(r,offer(valid_until='2001-01-01'),Settings())['status']=='Incompatible'
    assert engine.evaluate(r,offer(material='corrugatted cardboard'),Settings())['status']=='Requires Clarification'
    assert norm.terminology('duplex paperboard','duplex board')>50

def test_ranking_is_explainable_and_currency_groups_are_separate():
    r=norm.normalize(req());a=engine.evaluate(r,offer(),Settings());b=engine.evaluate(r,offer(catalog_id=2,price='100'),Settings());c=engine.evaluate(r,offer(catalog_id=3,currency='USD',price='.01'),Settings())
    ranked=engine.rank([b,a,c],Settings());assert Decimal(a['score'])>Decimal(b['score'])
    assert all(d['ranking_reasons'] and Decimal(d['score'])<=100 for d in ranked)

def test_inventory_pending_update_and_permission_approval_bypass(client):
    seed_offer();id=create_requirement(client);j=run_job(client,id)
    cid=j['candidates'][0]['id'];assert client.post('/api/v1/buyer-matching/shortlists',json={'job_id':j['id'],'candidate_ids':[cid,cid],'reason':'Duplicate stock allocation'}).status_code==422
    with connection() as c:c.execute("UPDATE stock_proposals SET status='Pending' WHERE id=1")
    assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).json()['stale']
    client.cookies.set('cp_session','match-owner');assert client.post('/api/v1/buyer-matching/shortlists/1/review',json={'action':'Approve','version':0,'reason':'Attempted bypass'}).status_code==403

def test_bad_inputs_and_unresolved_clarification_block_sourcing(client):
    raw=req().model_dump(mode='json');raw['unit']='pallets';assert client.post('/api/v1/buyer-matching/requirements/manual',json=raw).status_code==422
    raw=req().model_dump(mode='json');raw['evidence']=[{'source':'no-quotation'}];assert client.post('/api/v1/buyer-matching/requirements/manual',json=raw).status_code==422
    seed_offer(1,2000);id=create_requirement(client);j=run_job(client,id)
    response=client.post(f"/api/v1/buyer-matching/jobs/{j['id']}/clarification",json={'reason':'Buyer specifications require additional confirmation'});assert response.status_code==200
    assert client.get('/api/v1/buyer-matching/jobs/'+str(j['id'])).json()['needs_clarification']
    assert client.post('/api/v1/buyer-matching/shortlists',json={'job_id':j['id'],'candidate_ids':[j['candidates'][0]['id']],'reason':'Attempt to bypass clarification'}).status_code==409


@pytest.mark.parametrize('buyer',[4,5])
def test_asian_or_unknown_buyer_cannot_open_a_match_requirement(client,buyer):
    r=client.post('/api/v1/buyer-matching/requirements/manual',json=req(buyer_id=buyer).model_dump(mode='json'))
    assert r.status_code==422 and 'Buyer' in r.json()['detail']
    with connection() as c:assert c.execute('SELECT country FROM buyers WHERE id=?',(buyer,)).fetchone()[0] in ('Pakistan','')

def test_match_indexes_exist(client):
    with connection() as c:
        def cols(table):return {r[2] for n in [i[1] for i in c.execute(f'PRAGMA index_list({table})')] for r in c.execute(f'PRAGMA index_info({n})')}
        assert 'job_id' in cols('buyer_match_candidates') and 'processed' in cols('buyer_match_events')

# ---- export door-to-door logistics and material families (2026-12-02) ----
def _ev(request_kwargs=None,**offer_kwargs):
    return engine.evaluate(norm.normalize(req(**(request_kwargs or {}))),offer(**offer_kwargs),Settings())

def test_export_delivery_to_target_country_is_compatible_with_non_blocking_note():
    c=_ev({'delivery_location':'Hamburg, Germany'},location='Lahore warehouse')
    assert c['status']=='Exact Compatible' and not c['failed_constraints'] and not c['uncertain_fields']
    assert any('freight' in s and 'quotation' in s for s in c['checks'])

@pytest.mark.parametrize('place',['Dubai, UAE','Houston, United States','Paris, France'])
def test_gulf_usa_eu_destinations_pass(place):assert _ev({'delivery_location':place},location='Karachi')['status']=='Exact Compatible'

def test_destination_outside_target_markets_is_blocked_with_country_rule():
    c=_ev({'delivery_location':'Tokyo, Japan'});assert c['status']=='Incompatible' and any('Delivery location rule' in s and 'target markets' in s for s in c['failed_constraints'])

def test_unrecognised_destination_and_missing_fields_need_clarification_not_failure():
    assert _ev({'delivery_location':'Nowhereville'})['status']=='Requires Clarification'
    assert _ev({'delivery_location':None})['status']=='Requires Clarification'
    assert _ev({'delivery_date':None})['status']=='Requires Clarification'

def test_delivery_date_past_or_before_lead_time_still_fails():
    assert _ev({'delivery_date':'2001-01-01'})['status']=='Incompatible'
    far=(dt.date.today()+dt.timedelta(days=2)).isoformat()
    assert _ev({'delivery_date':far},lead_days=30)['status']=='Incompatible'

def test_board_build_matches_kraft_text_but_conflicts_with_white_top():
    assert norm.material_match('kraft corrugated board','K150/T125/K150')=='compatible'
    assert norm.material_match('test liner','K150/T125/K150')=='compatible'
    assert norm.material_match('white top corrugated','K150/T125/K150')=='conflict'
    assert norm.material_match('kraft','WT140/M100/WT140')=='conflict'
    assert norm.material_match('duplex board','K150/T125/K150')=='conflict'
    assert norm.material_match('corrugated board','K150/T125/K150')=='compatible'

def test_unknown_material_is_uncertain_not_failed():
    assert norm.material_match('mystery stuff','K150/T125/K150')=='unknown'
    assert norm.material_match('kraft corrugated board','corrugated')=='unknown'
    c=_ev({'material':'kraft corrugated board'},material='corrugated');assert c['status']=='Requires Clarification' and not c['failed_constraints']
    assert _ev({'material':'kraft corrugated board'},material='K150/T125/K150')['status']=='Exact Compatible'
    assert _ev({'material':'white top'},material='K150/T125/K150')['status']=='Incompatible'

def test_revise_requirement_makes_new_review_required_revision(client):
    old=create_requirement(client)
    r=client.post(f'/api/v1/buyer-matching/requirements/{old}/revise',json={'quantity':'500','delivery_location':'Rotterdam, Netherlands','delivery_date':'2099-06-01','reason':'Buyer corrected quantity and place'});assert r.status_code==200,r.text
    new=client.get('/api/v1/buyer-matching/requirements').json()['items'];by={x['id']:x for x in new}
    n=by[r.json()['requirement_id']];assert n['status']=='Needs Review' and n['payload']['quantity']=='500' and n['payload']['delivery_location']=='Rotterdam, Netherlands' and n['payload']['evidence']
    assert by[old]['status']=='Rejected'
    assert client.post(f'/api/v1/buyer-matching/requirements/{old}/revise',json={'quantity':'5','reason':'again please'}).status_code==409
