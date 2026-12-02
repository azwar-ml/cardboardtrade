import sqlite3
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from agents.buyer_rfq import api,storage
from agents.supplier_discovery.storage import connection

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path))
    with connection() as c:
        c.executescript("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,active INTEGER);CREATE TABLE sessions(token TEXT,user_id INTEGER,expires_at TEXT);CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT,country TEXT);CREATE TABLE enquiries(id TEXT PRIMARY KEY,company TEXT,received_at TEXT);INSERT INTO users VALUES(1,'admin',1),(2,'sales',1);INSERT INTO sessions VALUES('8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918',1,'2099'),('e04eb29020eaa961e99d3162635e9fe9585c5a1121bd88784c1378aa8837195c',2,'2099');INSERT INTO buyers VALUES(1,'Existing buyer','Germany'),(2,'Karachi buyer','Pakistan'),(3,'Unknown buyer','');")
    storage.migrate(connection)
    app=FastAPI();app.include_router(api.router)
    client=TestClient(app);client.cookies.set('cp_session','admin')
    yield client

def new(client):return client.post('/api/v1/buyer-rfq/rfqs',json={'source_id':'test-1','company':'Test Buyer','email':'test@example.invalid'}).json()['id']
def upload(client,id):
    r=client.post(f'/api/v1/buyer-rfq/rfqs/{id}/upload',files={'file':('rfq.csv',b'Product,Material,GSM,Quantity,Unit\nCarton,Kraft,300,10,pcs\n','text/csv')})
    assert r.status_code==200,r.text
    return r.json()

def test_review_lifecycle_and_immutable_history(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    assert d['workflow']['state']=='Needs Review'
    original=x['original'];draft=x['draft'];draft['line_items'][0]['quantity']=42
    r=client.patch(base+f"/extractions/{x['id']}",json={'draft':draft,'rejected':[],'version':0,'note':'Correct quantity'})
    assert r.status_code==200,r.text
    x=r.json()['extractions'][0];assert x['original']==original;assert x['draft']['line_items'][0]['quantity']==42
    assert client.patch(base+f"/extractions/{x['id']}",json={'draft':draft,'version':0,'note':'Stale edit'}).status_code==409
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':1,'action':'approve'}).status_code==200
    d=client.get(base).json()
    assert client.post(base+'/buyer',json={'buyer_id':1,'version':d['workflow']['version']}).status_code==200
    d=client.get(base).json()
    for target in ['Under Review','Ready for Matching','Closed']:
        r=client.post(base+'/state',json={'state':target,'version':d['workflow']['version']});assert r.status_code==200,r.text;d=r.json()
    assert client.post(base+'/state',json={'state':'Received','version':d['workflow']['version']}).status_code==409
    with connection() as c:
        with pytest.raises(sqlite3.IntegrityError):c.execute("UPDATE buyer_rfq_revisions SET note='tamper'")

def test_clarification_reply_and_no_approval_bypass(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    draft=x['draft'];draft['missing_fields']=['delivery location']
    r=client.patch(base+f"/extractions/{x['id']}",json={'draft':draft,'version':0,'note':'Missing destination'})
    assert r.status_code==200
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':1,'action':'approve'}).status_code==422
    d=client.post(base+'/clarifications',json={}).json();q=d['clarifications'][0]
    assert d['workflow']['state']=='Needs Clarification'
    assert client.post(base+f"/clarifications/{q['id']}/local",json={'version':0}).status_code==409
    d=client.post(base+f"/clarifications/{q['id']}/approve",json={'version':0}).json();q=d['clarifications'][0]
    assert client.post(base+f"/clarifications/{q['id']}/local",json={'version':q['version']}).status_code==200
    r=client.post(base+f"/clarifications/{q['id']}/reply/capture",json={'source_id':'reply-1','body':'Deliver Lahore'})
    assert r.status_code==200,r.text
    assert r.json()['workflow']['state']=='Needs Review'
    assert client.post(base+f"/clarifications/{q['id']}/reply/capture",json={'source_id':'reply-1','body':'Again'}).status_code==409
    version=r.json()['workflow']['version']
    assert client.post(base+'/buyer',json={'buyer_id':1,'version':version}).status_code==200

def test_intake_idempotency_permissions_and_validation(client):
    id=new(client);assert new(client)==id
    client.cookies.set('cp_session','sales')
    assert client.post('/api/v1/buyer-rfq/rfqs',json={'source_id':'forbidden'}).status_code==403
    client.cookies.clear();assert client.get('/api/v1/buyer-rfq/summary').status_code==401

def test_source_validation_and_recovery(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}'
    assert client.post(base+'/upload',files={'file':('bad.pdf',b'not a PDF','application/pdf')}).status_code==422
    d=upload(client,id);x=d['extractions'][0]
    assert client.get(base+f"/extractions/{x['id']}/source").content.startswith(b'Product,')
    assert client.get(base+'/extractions/999/source').status_code==404
    assert client.post(base+'/upload',files={'file':('duplicate.csv',b'Product,Material,GSM,Quantity,Unit\nCarton,Kraft,300,10,pcs\n','text/csv')}).status_code==200
    with connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_rfq_extractions').fetchone()[0]==1
        c.execute("UPDATE buyer_rfq_workflow SET state='Extracting'")
    storage.recover(connection);storage.recover(connection)
    d=client.get(base).json()
    assert d['workflow']['state']=='Needs Review'
    assert len([e for e in d['events'] if e['event_type']=='rfq.extraction_interrupted'])==1

def test_invalid_numeric_and_unit_approval(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    draft=x['draft'];draft['line_items'][0]['unit']='unknown'
    assert client.patch(base+f"/extractions/{x['id']}",json={'draft':draft,'version':0,'note':'Invalid unit review'}).status_code==200
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':1,'action':'approve'}).status_code==422
    draft['line_items'][0]['quantity']=-1
    assert client.patch(base+f"/extractions/{x['id']}",json={'draft':draft,'version':1,'note':'Invalid quantity'}).status_code==422

def test_rejected_items_and_cross_rfq_ownership(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    assert client.patch(base+f"/extractions/{x['id']}",json={'draft':x['draft'],'rejected':[0],'version':0,'note':'Reject invalid source item'}).status_code==200
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':1,'action':'approve'}).status_code==422
    other=client.post('/api/v1/buyer-rfq/rfqs',json={'source_id':'other','company':'Other'}).json()['id']
    assert client.get(f"/api/v1/buyer-rfq/rfqs/{other}/extractions/{x['id']}/source").status_code==404


def test_asian_or_unknown_buyer_cannot_be_linked_or_made_ready_for_matching(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    version=d['workflow']['version']
    for buyer in (2,3):
        r=client.post(base+'/buyer',json={'buyer_id':buyer,'version':version})
        assert r.status_code==422 and 'Buyer' in r.json()['detail']
    r=client.post(base+'/buyer',json={'buyer_id':1,'version':version});assert r.status_code==200,r.text
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':0,'action':'approve'}).status_code==200
    d=client.post(base+'/state',json={'state':'Under Review','version':client.get(base).json()['workflow']['version']}).json()
    with connection() as c:c.execute("UPDATE buyers SET country='Pakistan' WHERE id=1")
    r=client.post(base+'/state',json={'state':'Ready for Matching','version':client.get(base).json()['workflow']['version']})
    assert r.status_code==422 and 'target markets' in r.json()['detail']
    with connection() as c:assert c.execute("SELECT country FROM buyers WHERE id=1").fetchone()[0]=='Pakistan'


def test_ready_for_matching_needs_a_linked_eligible_buyer(client):
    id=new(client);base=f'/api/v1/buyer-rfq/rfqs/{id}';d=upload(client,id);x=d['extractions'][0]
    assert client.post(base+'/decision',json={'extraction_id':x['id'],'version':0,'action':'approve'}).status_code==200
    d=client.post(base+'/state',json={'state':'Under Review','version':client.get(base).json()['workflow']['version']}).json()
    assert d['workflow']['buyer_id'] is None
    r=client.post(base+'/state',json={'state':'Ready for Matching','version':d['workflow']['version']})
    assert r.status_code==422 and r.json()['detail']=='Link an eligible buyer before matching'
    assert client.get(base).json()['workflow']['state']=='Under Review'
    r=client.post(base+'/buyer',json={'buyer_id':1,'version':d['workflow']['version']});assert r.status_code==200,r.text
    r=client.post(base+'/state',json={'state':'Ready for Matching','version':r.json()['workflow']['version']})
    assert r.status_code==200 and r.json()['workflow']['state']=='Ready for Matching'


def test_rfq_created_from_enquiry_extracts_its_stored_attachment(client,tmp_path):
    files=tmp_path/'files'/'enquiries'/'CP-1';files.mkdir(parents=True)
    (files/'spec.csv').write_bytes(b'Product,Material,GSM,Quantity,Unit,Size\nCarton,Kraft,300,10,pcs,400x300x300 mm\n')
    with connection() as c:
        c.executescript("ALTER TABLE enquiries ADD COLUMN email TEXT;ALTER TABLE enquiries ADD COLUMN message TEXT;ALTER TABLE enquiries ADD COLUMN attachments TEXT;")
        c.execute("INSERT INTO enquiries(id,company,received_at,email,message,attachments) VALUES('CP-1','Acme','2026-12-01','a@example.invalid','Need cartons',?)",('["enquiries/CP-1/spec.csv","enquiries/CP-1/missing.csv","../../outside.csv"]',))
    r=client.post('/api/v1/buyer-rfq/rfqs',json={'source_id':'CP-1','enquiry_id':'CP-1'})
    assert r.status_code==200,r.text
    assert r.json()['extraction_status']=='Completed'
    d=client.get(f"/api/v1/buyer-rfq/rfqs/{r.json()['id']}").json()
    assert d['workflow']['state']=='Needs Review' and len(d['extractions'])==1
    assert d['extractions'][0]['draft']['line_items'][0]['dimensions']['raw']=='400 x 300 x 300 mm'
    # a second call neither duplicates the extraction nor fails
    assert client.post('/api/v1/buyer-rfq/rfqs',json={'source_id':'CP-1','enquiry_id':'CP-1'}).json()['id']==r.json()['id']
    assert len(client.get(f"/api/v1/buyer-rfq/rfqs/{r.json()['id']}").json()['extractions'])==1
    assert client.get(f"/api/v1/buyer-rfq/rfqs/{r.json()['id']}/extractions/{d['extractions'][0]['id']}/source").status_code==200
