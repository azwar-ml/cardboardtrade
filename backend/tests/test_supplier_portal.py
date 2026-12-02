import datetime as dt
import base64
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.supplier_discovery import onboarding, portal, portal_migration
from agents.buyer_matching import inventory


def test_supplier_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('SUPPLIER_EMAIL_MODE', 'test')
    monkeypatch.setenv('SUPPLIER_PUBLIC_URL', 'https://example.test')
    path = tmp_path / 'trade.db'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER);
          CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
          CREATE TABLE vendors(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT,email TEXT,status TEXT);
          CREATE TABLE discovery_leads(id INTEGER PRIMARY KEY,company TEXT,email TEXT,linked_vendor_id INTEGER,country TEXT);
          INSERT INTO users VALUES(1,'admin@example.test','admin',1);
          INSERT INTO sessions VALUES('8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918',1,'2099-01-01');
          INSERT INTO vendors VALUES(1,'EXIST','Existing Supplier','existing@example.test','active');
          INSERT INTO discovery_leads VALUES(1,'Discovered Supplier','discover@example.test',NULL,'Pakistan');
        """)
    backup = portal_migration.migrate(path)
    assert portal_migration.migrate(path) is None
    with closing(sqlite3.connect(backup)) as snapshot:
        assert snapshot.execute('SELECT code,name FROM vendors').fetchall() == [('EXIST', 'Existing Supplier')]
        assert not snapshot.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_profiles'").fetchone()

    app = FastAPI()
    app.include_router(portal.router)
    app.include_router(onboarding.router)
    base = '/api/v1/supplier-portal'
    tokens = []
    def capture(payload, identifier, authorization):
        tokens.append(re.search(r'token=([A-Za-z0-9_-]+)', payload['text'])[1])
        return {'id': 'test-' + identifier, 'status': 'Test accepted'}

    monkeypatch.setattr(portal, 'deliver', capture)
    operator = TestClient(app, cookies={'cp_session': 'admin'})
    public = TestClient(app)
    first = TestClient(app)
    second = TestClient(app)
    password = 'test-passphrase-2026'
    application = public.post('/api/v1/supplier-onboarding/applications', json={
        'company': 'Applicant Supplier', 'representative': 'Test Operator', 'email': 'applicant@example.test',
        'phone': '03001234567', 'address': 'Industrial Estate', 'city': 'Lahore',
        'country': 'Pakistan',
        'business_type': 'Manufacturer', 'categories': 'Cartons',
    })
    assert application.status_code == 201
    application_id = application.json()['id']
    applicant = operator.post(base + '/admin/link', json={'application_id': application_id})
    assert applicant.status_code == 200
    applicant_route = f'{base}/admin/vendors/{applicant.json()["vendor_id"]}'
    # OQ-054: an unapproved application cannot be invited; the admin approves it first.
    assert operator.post(applicant_route + '/invite', json={}).status_code == 409 and not tokens
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE supplier_applications SET status='Approved' WHERE id=?", (application_id,))
    expired = operator.post(applicant_route + '/invite', json={}).json()
    expired_token = tokens[-1]
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE supplier_access_tokens SET expires_at='2000-01-01' WHERE id=?", (expired['id'],))
    assert public.post(base + '/register', json={'token': expired_token, 'password': password}).status_code == 400
    revoked = operator.post(applicant_route + '/invite', json={}).json()
    revoked_token = tokens[-1]
    assert operator.post(applicant_route + f'/invitations/{revoked["id"]}/revoke').status_code == 200
    assert public.post(base + '/register', json={'token': revoked_token, 'password': password}).status_code == 400
    assert operator.post(applicant_route + '/invite', json={}).status_code == 200
    assert public.post(base + '/register', json={'token': tokens[-1], 'password': password}).status_code == 200
    discovered = operator.post(base + '/admin/link', json={'discovery_id': 1}).json()['vendor_id']
    assert operator.post(base + '/admin/link', json={'discovery_id': 1}).json()['vendor_id'] == discovered
    assert operator.post(base + '/admin/link', json={'vendor_id': 1}).json() == {'vendor_id': 1}
    assert operator.post(base + '/admin/link', json={'company': 'Existing Supplier', 'email': 'other@example.test'}).status_code == 409

    # OQ-054: a discovered (not yet approved) supplier and a supplier with no Pakistan evidence are blocked.
    assert 'approved by an admin' in operator.post(f'{base}/admin/vendors/{discovered}/invite', json={}).json()['detail']
    assert 'Pakistan' in operator.post(f'{base}/admin/vendors/1/invite', json={}).json()['detail']
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET status='active' WHERE id=?", (discovered,))
        conn.execute("INSERT INTO discovery_leads(id,company,linked_vendor_id,country) VALUES(900,'Existing',1,'Pakistan')")
    for client, vendor, email in ((first, 1, 'existing@example.test'), (second, discovered, 'discover@example.test')):
        route = f'{base}/admin/vendors/{vendor}'
        invitation = operator.post(route + '/invite', json={})
        assert invitation.status_code == 200
        token = tokens[-1]
        assert operator.post(route + '/invite', json={}).status_code == 409
        assert operator.post(route + '/invite', json={'resend': True}).status_code == 200
        assert public.post(base + '/register', json={'token': token, 'password': password}).status_code == 400
        token = tokens[-1]
        access = {'token': token, 'password': password}
        assert public.post(base + '/register', json=access).status_code == 200
        assert public.post(base + '/register', json=access).status_code == 400
        assert client.post(base + '/login', json={'email': email, 'password': password}).status_code == 200
        assert operator.get(route).json()['invitations'][0]['state'] == 'Accepted'

    assert first.post(base + '/records/company', json={'key': 'profile', 'title': 'Existing Supplier', 'country': 'United States', 'city': 'Lahore', 'facility_address': 'Industrial Estate'}).status_code == 422
    company = first.post(base + '/records/company', json={'key': 'profile', 'title': 'Existing Supplier', 'country': 'Pakistan', 'city': 'Lahore', 'facility_address': 'Industrial Estate'}).json()
    product = first.post(base + '/records/product', json={'key': 'sku-01', 'title': 'Box'}).json()
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    stock = {'key': 'lot-01', 'title': 'Box lot', 'parent_id': product['id'], 'quantity': 200,
             'moq': 50, 'price': '2.10', 'currency': 'USD', 'valid_until': today, 'confirmed': today,
             'length_mm': 100, 'width_mm': 200, 'height_mm': 300,
             'warehouse': 'Lahore', 'availability': 'Ready stock', 'evidence': 'Reviewed stock count'}
    assert second.post(base + '/records/stock', json=stock).status_code == 404
    assert second.get(base + '/admin/vendors/1').status_code == 401
    assert second.get(base + '/records').json()['items'] == []
    lot = first.post(base + '/records/stock', json=stock).json()
    assert first.post(base + '/records/stock', json=stock).json() == lot
    doc = first.post(base + '/files/document', json={'name': 'sample.pdf', 'content': 'JVBERi0xLjQK'}).json()
    assert first.get(f'{base}/files/{doc["revision_id"]}').status_code == 200
    assert second.get(f'{base}/files/{doc["revision_id"]}').status_code == 404
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    for item in (doc, company, product, lot):
        assert operator.post(base + '/admin/vendors/1/review', json={'revision_id': item['revision_id'], 'decision': 'Approved', 'reason': 'Reviewed'}).status_code == 200
    assert operator.get(base + '/admin/inventory').json()['total'] == 1
    assert operator.get(base + '/admin/summary').json()['available_pieces'] == 200
    catalog_schema = Path(__file__).resolve().parents[1] / 'agents/supplier_catalog_intake/schema.sql'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(catalog_schema.read_text(encoding='utf8'))
        conn.executescript("""
          CREATE TABLE qualification_jobs(id INTEGER PRIMARY KEY, lead_id INTEGER, kind TEXT, status TEXT, review_status TEXT, report TEXT, finished_at TEXT);
          CREATE TABLE stock_policies(vendor_id INTEGER PRIMARY KEY, enabled INTEGER, excluded INTEGER, opted_out INTEGER);
          INSERT INTO discovery_leads VALUES(2,'Existing Supplier','existing@example.test',1,'Pakistan');
          INSERT INTO stock_policies VALUES(1,1,0,0);
          INSERT INTO qualification_jobs VALUES(1,2,'verification','Completed','Reviewed',
             '{"findings":[{"category":"identity","result":"Supported"}]}',NULL);
          INSERT INTO catalog_jobs(id,vendor_id,fingerprint,name,kind,created_by,created_at,updated_at)
          VALUES('job',1,'catalog-hash','catalog.csv','csv',1,'2026-01-01','2026-01-01');
          INSERT INTO catalog_rows(id,job_id,ordinal,source,raw,data,identity,status,published_id)
          VALUES(1,'job',1,'{}','{}','{}','box','Published',1);
          INSERT INTO catalog_audit(job_id,row_id,user_id,action,detail,created_at)
          VALUES('job',1,1,'Published','{}','2026-01-01');
        """)
        conn.execute("""
          INSERT INTO catalog_products(id,vendor_id,identity,data,source,row_id,created_at,updated_at)
          VALUES(1,1,'box',?,?,1,'2026-01-01','2026-01-01')
        """, (json.dumps({'name': 'Box'}), json.dumps({'demo': False, 'job_id': 'job', 'row_id': 1, 'content_sha256': 'catalog-hash'})))
    link_url = f'{base}/admin/vendors/1/stock/{lot["id"]}/commercial-link'
    catalog_upload = first.post(base + '/files/catalog', json={
        'name': 'supplier-catalog.csv', 'content': base64.b64encode(b'Product,Category\nBox,Corrugated\n').decode(),
    })
    assert catalog_upload.status_code == 200
    queued_revision = catalog_upload.json()['revision_id']
    queue_url = f'{base}/admin/vendors/1/catalogs/{queued_revision}/queue'
    queued = operator.post(queue_url)
    assert queued.status_code == 200 and queued.json()['duplicate'] is False
    assert operator.post(queue_url).json() == {'id': queued.json()['id'], 'duplicate': True}
    assert operator.post(link_url, json={'catalog_id': 1}).status_code == 200
    assert operator.post(link_url, json={'catalog_id': 1}).status_code == 200
    with portal.connection() as conn:
        offer = inventory.offers(conn, SimpleNamespace(fresh_days=7))[0]
        assert offer['verified'] and offer['quantity'] == 200 and offer['stock_evidence']['portal_stock_id'] == lot['id']
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=8)
        assert not inventory.offers(conn, SimpleNamespace(fresh_days=7), later)[0]['verified']
        monitor = {'availability': 'Confirmed', 'quantity': 190, 'quantity_unit': 'piece',
                   'price': '2.15', 'price_unit': 'piece', 'currency': 'USD'}
        message = {'id': 89, 'vendor_id': 1, 'simulated': 0, 'direction': 'incoming', 'created_at': today}
        portal.stage_monitor_update(conn, 1, message, 77, list(monitor), monitor, 1)
    monitored = first.get(f'{base}/records/{lot["id"]}/history').json()['items'][0]
    assert monitored['payload']['quantity'] == 190 and monitored['decision'] is None
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    assert operator.post(base + '/admin/vendors/1/review', json={'revision_id': monitored['id'], 'decision': 'Approved', 'reason': 'Reconfirmation reviewed'}).status_code == 200
    assert operator.get(base + '/admin/summary').json()['available_pieces'] == 190
    # Controlled [TEST] suppliers flow through the workflow but are counted apart from genuine totals.
    before = operator.get(base + '/admin/summary').json()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET name='[TEST] '||name WHERE id=1")
    totals = operator.get(base + '/admin/summary').json()
    test = totals['controlled_test']
    assert test['suppliers'] == 1 and test['registered'] == 1
    assert totals['registered'] == before['registered'] - 1
    assert totals['available_lots'] + test['available_lots'] == before['available_lots']
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET name=substr(name,8) WHERE id=1")
    assert operator.get(base + '/admin/summary').json()['controlled_test']['suppliers'] == 0
    assert first.post(base + '/records/stock', json={**stock, 'quantity': 180}).json()['revision_id'] != lot['revision_id']
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    with portal.connection() as conn:
        assert not inventory.offers(conn, SimpleNamespace(fresh_days=7))[0]['verified']
    assert len(first.get(f'{base}/records/{lot["id"]}/history').json()['items']) == 3
    assert second.get(f'{base}/records/{lot["id"]}/history').status_code == 404
    assert public.post(base + '/forgot-password', json={'email': 'existing@example.test'}).status_code == 200
    reset = {'token': tokens[-1], 'password': 'replacement-password-2026'}
    assert public.post(base + '/reset-password', json=reset).status_code == 200
    assert public.post(base + '/reset-password', json=reset).status_code == 400
    assert first.get(base + '/me').status_code == 401
    assert first.post(base + '/login', json={'email': 'existing@example.test', 'password': reset['password']}).status_code == 200
    assert operator.post(base + '/admin/vendors/1/suspension', json={'suspended': True, 'reason': 'Test'}).status_code == 200
    assert first.get(base + '/me').status_code == 401
