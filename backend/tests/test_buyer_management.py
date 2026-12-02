import sqlite3
from fastapi import FastAPI
from fastapi.testclient import TestClient
from agents.buyer_discovery import api,storage
from agents.buyer_discovery.providers import query_for

def test_management_and_review_are_durable_and_protected(tmp_path,monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR',str(tmp_path))
    with storage.connection() as c:
        c.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER); CREATE TABLE sessions(token TEXT,user_id INTEGER,expires_at TEXT); CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT);')
        c.execute("INSERT INTO users VALUES(1,'admin@example.test','admin',1)")
        c.execute("INSERT INTO users VALUES(2,'sales@example.test','sales',1)")
        c.execute("INSERT INTO sessions VALUES('8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918',1,'2099-01-01')")
        c.execute("INSERT INTO sessions VALUES('e04eb29020eaa961e99d3162635e9fe9585c5a1121bd88784c1378aa8837195c',2,'2099-01-01')")
    storage.migrate()
    app=FastAPI();app.include_router(api.router)
    client=TestClient(app)
    assert client.get('/api/v1/buyer-discovery/settings').status_code==401
    client.cookies.set('cp_session','sales')
    assert client.post('/api/v1/buyer-discovery/settings',json={}).status_code==403
    client.cookies.set('cp_session','admin')
    assert client.post('/api/v1/buyer-discovery/settings',json={'city':'Lahore','industry':'food manufacturers'}).status_code==200
    assert client.get('/api/v1/buyer-discovery/settings').json()['settings']['city']=='Lahore'
    assert client.post('/api/v1/buyer-discovery/automation/resume',json={}).status_code==403
    assert client.get('/api/v1/buyer-discovery/settings').json()['enabled'] is False
    assert client.post('/api/v1/buyer-discovery/automation/pause',json={}).status_code==200
    with storage.connection() as c:
        assert c.execute('SELECT enabled,next_run_at FROM buyer_discovery_schedule').fetchone()[:] == (0,None)
        assert c.execute('SELECT count(*) FROM buyer_discovery_jobs').fetchone()[0] == 0
    monkeypatch.setenv('BUYER_DISCOVERY_LIVE_ENABLED','0')
    assert client.post('/api/v1/buyer-discovery/jobs',json={'mode':'automatic'}).status_code==403
    with storage.connection() as c:
        lead,_=storage.save_lead(c,{'company':'Fixture Food','website':'https://fixture.example','country':'United States'},'fixture','test',[])
    for action,status in [('approve','Approved'),('reject','Rejected'),('duplicate','Duplicate'),('reopen','Pending Review')]:
        assert client.post(f'/api/v1/buyer-discovery/leads/{lead}/review',json={'action':action}).json()['status']==status
    assert len(client.get('/api/v1/buyer-discovery/activity').json()['items'])==7

def test_buyer_query_has_no_supplier_prefix():
    query=query_for({'city':'Lahore','industry':'food manufacturers','product':'cartons'})
    assert 'food manufacturers' in query
    assert '-"packaging manufacturer"' in query
    assert 'Pakistan packaging manufacturer' not in query
