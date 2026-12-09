import datetime as dt
import base64
import json
import re
import runpy
import sqlite3
from contextlib import closing
from email import policy
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agents.supplier_discovery import buyer_listings, portal, portal_migration
from agents.buyer_matching import inventory
from tests.test_supplier_workspace_flow import ONBOARDING_PROFILE, upload_checklist


@pytest.fixture
def trade_ops_app(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('CARDBOARD_SERVICES', 'supplier_portal,catalog,operations')
    monkeypatch.setenv('CARDBOARD_WORKERS', 'none')
    monkeypatch.setenv('CARDBOARD_RUN_MIGRATIONS', '0')
    monkeypatch.setenv('CARDBOARD_RUN_RECOVERY', '0')
    monkeypatch.setenv('CARDBOARD_DISABLE_PROVIDERS', '1')
    monkeypatch.setenv('STOCK_EMAIL_MODE', 'mock')
    monkeypatch.setenv('SUPPLIER_EMAIL_MODE', 'mock')
    monkeypatch.setenv('SUPPLIER_PUBLIC_URL', 'https://example.test')
    # Execute the real entry point with fresh route registration regardless of import order.
    entrypoint = Path(__file__).resolve().parents[1] / 'main.py'
    app = runpy.run_path(str(entrypoint))['app']
    with TestClient(app):
        yield app


def test_manager_can_onboard_and_invite_own_supplier(tmp_path, trade_ops_app):
    path = tmp_path / 'trade.db'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER,name TEXT);
          CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
          CREATE TABLE vendors(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT,email TEXT,status TEXT,
              am_user_id INTEGER,city TEXT,address TEXT);
          INSERT INTO users VALUES(1,'staff@example.test','supplier_manager',1,'Manager');
          INSERT INTO users VALUES(2,'other@example.test','supplier_manager',1,'Other manager');
          INSERT INTO users VALUES(3,'sales@example.test','sales',1,'Sales');
        """)
        for user_id in (1, 2, 3):
            conn.execute("INSERT INTO sessions VALUES(?,?,'2099-01-01')", (portal.digest(f'user-{user_id}'), user_id))
    portal_migration.migrate(path)
    owner, other, sales = (TestClient(trade_ops_app, cookies={'cp_session': f'user-{i}'}) for i in (1, 2, 3))
    supplier = TestClient(trade_ops_app)
    base = '/api/v1/supplier-portal'
    url = base + '/admin/managed-suppliers'
    intake = {'company': 'Managed Cartons', 'email': 'supplier@example.test', 'city': 'Lahore',
              'address': '123 Factory Road', 'evidence': 'Verified factory registration in Pakistan'}
    assert supplier.post(url, json=intake).status_code == 401
    assert sales.post(url, json=intake).status_code == 403
    created = owner.post(url, json=intake)
    assert created.status_code == 201, created.text
    vendor = created.json()['vendor_id']
    assert owner.post(url, json=intake).status_code == 409
    assert other.get(url).json()['items'] == []
    assert owner.get(url).json()['items'][0]['id'] == vendor
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('SELECT count(*) FROM supplier_applications').fetchone()[0] == 1
        assert conn.execute('SELECT status,assigned_to FROM supplier_applications').fetchone() == ('Approved', 1)
    invite_url = f'{base}/admin/vendors/{vendor}/invite'
    assert other.post(invite_url, json={}).status_code == 403
    invited = owner.post(invite_url, json={})
    assert invited.status_code == 200, invited.text
    result = invited.json()
    assert result['mode'] == 'mock'
    revoke = f'{base}/admin/vendors/{vendor}/invitations/{result["id"]}/revoke'
    assert other.post(revoke).status_code == 403
    assert owner.post(revoke).status_code == 200
    result = owner.post(invite_url, json={}).json()
    message = BytesParser(policy=policy.default).parsebytes((tmp_path / 'outbox' / 'stock-monitor' / result['outbox_file']).read_bytes())
    token = re.search(r'token=([A-Za-z0-9_-]+)', message.get_body(preferencelist=('plain',)).get_content())[1]
    password = 'test-passphrase-2026'
    access = {'token': token, 'password': password}
    assert supplier.post(base + '/register', json=access).status_code == 200
    assert supplier.post(base + '/register', json=access).status_code == 400
    assert supplier.post(base + '/login', json={'email': intake['email'], 'password': password}).status_code == 200


def test_supplier_workflow_without_discovery(tmp_path, monkeypatch, trade_ops_app):
    path = tmp_path / 'trade.db'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER,name TEXT);
          CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
          CREATE TABLE vendors(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT,email TEXT,status TEXT,am_user_id INTEGER);
          CREATE TABLE discovery_leads(id INTEGER PRIMARY KEY,company TEXT,email TEXT,linked_vendor_id INTEGER,country TEXT);
          INSERT INTO users VALUES(1,'admin@example.test','admin',1,'Test Super Admin');
          INSERT INTO sessions VALUES('8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918',1,'2099-01-01');
          INSERT INTO vendors VALUES(1,'EXIST','Existing Supplier','existing@example.test','active',NULL);
          INSERT INTO discovery_leads VALUES(1,'Discovered Supplier','discover@example.test',NULL,'Pakistan');
        """)
        conn.execute("INSERT INTO users VALUES(2,'sales@example.test','sales',1,'Test Sales')")
        conn.execute("INSERT INTO sessions VALUES(?,2,'2099-01-01')", (portal.digest('sales'),))
        for identity, role in ((3, 'supplier_manager'), (4, 'finance')):
            conn.execute('INSERT INTO users VALUES(?,?,?,1,?)', (identity, role + '@example.test', role, role))
            conn.execute("INSERT INTO sessions VALUES(?,?,'2099-01-01')", (portal.digest(role), identity))
        conn.execute("INSERT INTO users VALUES(5,'other-manager@example.test','supplier_manager',1,'Other Manager')")
        conn.execute("INSERT INTO sessions VALUES(?,5,'2099-01-01')", (portal.digest('other-manager'),))
    backup = portal_migration.migrate(path)
    assert portal_migration.migrate(path) is None
    with closing(sqlite3.connect(backup)) as snapshot:
        assert snapshot.execute('SELECT code,name FROM vendors').fetchall() == [('EXIST', 'Existing Supplier')]
        assert not snapshot.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_profiles'").fetchone()

    app = trade_ops_app
    base = '/api/v1/supplier-portal'
    tokens = []
    deliver = portal.deliver

    def capture(payload, identifier, authorization):
        result = deliver(payload, identifier, authorization)
        tokens.append(re.search(r'token=([A-Za-z0-9_-]+)', payload['text'])[1])
        return result

    monkeypatch.setattr(portal, 'deliver', capture)
    operator = TestClient(app, cookies={'cp_session': 'admin'})
    sales = TestClient(app, cookies={'cp_session': 'sales'})
    manager = TestClient(app, cookies={'cp_session': 'supplier_manager'})
    finance = TestClient(app, cookies={'cp_session': 'finance'})
    public = TestClient(app)
    first = TestClient(app)
    second = TestClient(app)
    readiness = public.get('/readyz')
    assert readiness.status_code == 200
    assert readiness.json()['workers'] == []
    assert set(readiness.json()['services']) == {'supplier_portal', 'catalog', 'operations'}
    assert public.get('/api/v1/discovery/summary').status_code == 404
    password = 'test-passphrase-2026'
    application = operator.post('/api/v1/supplier-onboarding/applications', json={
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
    company = first.post(base + '/records/company', json={'key': 'profile', 'title': 'Existing Supplier', 'country': 'Pakistan', 'city': 'Lahore', 'facility_address': 'Industrial Estate', **ONBOARDING_PROFILE}).json()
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
    state = first.get(base + '/me').json()['onboarding']
    assert state['required'] and state['status'] == 'Incomplete'
    assert sum(row['required'] for row in state['documents']) == 6
    assert sum(not row['required'] for row in state['documents']) == 3
    assert first.post(base + '/onboarding/submit').status_code == 409
    assert first.post(base + '/files/document', json={'name': 'sample.pdf', 'content': 'JVBERi0xLjQK'}).status_code == 422
    meeting_url = base + '/admin/vendors/1/onboarding/meeting'
    meeting = {'starts_at': (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat(),
               'link': 'https://meet.example.test/supplier', 'note': 'Discuss factory capacity'}
    assert operator.post(meeting_url, json=meeting).status_code == 409
    documents = upload_checklist(first)
    doc = documents[0]
    assert operator.post(base + '/admin/vendors/1/review', json={
        'revision_id': doc['revision_id'], 'decision': 'Approved', 'reason': 'Not submitted yet',
    }).status_code == 409
    assert first.post(base + '/onboarding/submit').status_code == 200
    assert first.post(base + '/onboarding/submit').status_code == 200
    assert operator.get(base + '/admin/vendors/1').json()['onboarding']['status'] == 'Pending review'
    assert operator.post(base + '/admin/vendors/1/review', json={
        'revision_id': company['revision_id'], 'decision': 'Approved', 'reason': 'Too early',
    }).status_code == 409
    assert first.get(f'{base}/files/{doc["revision_id"]}').status_code == 200
    assert second.get(f'{base}/files/{doc["revision_id"]}').status_code == 404
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    record_url = f'{base}/admin/records/{doc["id"]}'
    file_url = f'{base}/admin/files/{doc["revision_id"]}?inline=true'
    review_url = base + '/admin/vendors/1/review'
    decision = {'revision_id': doc['revision_id'], 'decision': 'Approved', 'reason': 'Reviewed'}
    assert manager.get(base + '/admin/verification', params={'status': 'all'}).json()['total'] == 0
    assert manager.get(file_url).status_code == 404
    assert manager.get(record_url).status_code == 404
    assert manager.get(record_url + '/history').status_code == 404
    assert manager.post(review_url, json=decision).status_code == 404
    assert operator.post(record_url + '/assign', json={'user_id': 3}).status_code == 200
    assert manager.get(file_url).status_code == 200
    delegated = manager.get(record_url).json()
    assert delegated['related']['company'] is None and delegated['related']['parent'] is None
    assert {item['id'] for item in delegated['related']['documents']} <= {doc['id']}
    assert manager.get(record_url + '/history').status_code == 200
    assert manager.get(f'{base}/admin/records/{lot["id"]}').status_code == 404
    assert [item['id'] for item in manager.get(base + '/admin/verification', params={'status': 'all'}).json()['items']] == [doc['id']]
    assert manager.post(review_url, json=decision).status_code == 200
    assert operator.post(record_url + '/assign', json={'user_id': None}).status_code == 200
    assert manager.get(file_url).status_code == 404
    with portal.connection() as conn:
        conn.execute('UPDATE vendors SET am_user_id=3 WHERE id=1')
    other_manager = TestClient(app, cookies={'cp_session': 'other-manager'})
    assert other_manager.get(record_url).status_code == 404
    assert other_manager.get(file_url).status_code == 404
    assert other_manager.post(review_url, json=decision).status_code == 404
    assert manager.get(file_url).status_code == 200
    assert finance.get(f'{base}/admin/files/{doc["revision_id"]}').status_code == 403
    for item in (*documents, company, product, lot):
        assert manager.post(base + '/admin/vendors/1/review', json={'revision_id': item['revision_id'], 'decision': 'Approved', 'reason': 'Reviewed'}).status_code == 200
    assert manager.get(base + '/admin/inventory').status_code == 403
    assert sales.get(base + '/admin/inventory').status_code == 403
    assert finance.get(base + '/admin/inventory').json()['items'][0]['price'] == '2.10'
    item = manager.get(f'{base}/admin/records/{lot["id"]}').json()
    assert item['record']['payload']['quantity'] == 200
    assert all('price' not in row['payload'] for row in [item['record'], *item['revisions']])
    assert manager.get(f'{base}/admin/records/{lot["id"]}/history').json()['items'][0]['payload'].get('price') is None
    assert 'price' not in manager.get(base + '/admin/verification', params={'kind':'stock', 'status':'all'}).json()['items'][0]['facts']
    assert finance.get(base + '/admin/verification').status_code == 403
    assert manager.get(base + '/admin/vendors/1').status_code == 403
    assert operator.get(base + '/admin/inventory').json()['total'] == 1
    assert operator.get(base + '/admin/summary').json()['available_pieces'] == 200
    buyer_catalog = base + '/public/buyer-listings'

    def active_cards():
        with portal.connection() as db:
            return buyer_listings.visible_cards(db)

    assert public.get(buyer_catalog).status_code == 410
    listing_url = f'{base}/admin/stock/{lot["id"]}/buyer-listing'
    assert active_cards() == []
    visibility = operator.get(listing_url).json()
    publish = {'visible': True, 'title': 'Shipping carton',
               'expected_revision_id': visibility['revision_id'], 'expected_approval_id': visibility['approval_id']}
    assert first.post(listing_url, json=publish).status_code == 401
    assert sales.post(listing_url, json=publish).status_code == 403
    assert other_manager.post(listing_url, json=publish).status_code == 403
    assert finance.post(listing_url, json=publish).status_code == 403
    assert operator.post(listing_url, json={**publish, 'expected_approval_id': 999}).status_code == 409
    with portal.connection() as conn:
        conn.execute('UPDATE vendors SET am_user_id=3 WHERE id=1')
    assert manager.get(listing_url).json() == visibility
    assert manager.post(listing_url, json=publish).status_code == 200
    card = active_cards()[0]
    assert public.get(buyer_catalog).status_code == 410
    assert card == {'reference': card['reference'], 'title': 'Shipping carton',
                    'size_mm': [100, 200, 300], 'ply': None, 'gsm': None}
    with portal.connection() as conn:
        assert not portal.eligible_stock(conn, dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=8), published_only=True)
    assert manager.post(listing_url, json={**publish, 'visible': False}).status_code == 200
    assert active_cards() == []
    assert operator.post(listing_url, json=publish).status_code == 200
    assert first.get(base + '/me').json()['onboarding']['approved']
    assert first.post(meeting_url, json=meeting).status_code == 401
    assert sales.post(meeting_url, json=meeting).status_code == 403
    assert sales.get(f'{base}/admin/files/{doc["revision_id"]}').status_code == 403
    assert operator.post(meeting_url, json={**meeting, 'link': 'http://meet.example.test/'}).status_code == 422
    assert operator.post(meeting_url, json={**meeting, 'starts_at': '2000-01-01T00:00:00Z'}).status_code == 422
    booked = operator.post(meeting_url, json=meeting)
    assert booked.status_code == 200, booked.text
    supplier_message = first.get(base + '/records', params={'kind': 'message'}).json()['items'][0]
    assert supplier_message['payload']['link'] == meeting['link']
    assert supplier_message['payload']['note'] == meeting['note']
    assert first.post(base + '/records/message', json={
        'key': 'onboarding-meeting', 'title': 'Unexpected replacement', 'details': 'Reserved reference',
    }).status_code == 422
    assert first.post(base + '/records/message', json={
        'key': 'supplier-reply', 'title': 'Meeting confirmed', 'details': 'Thank you, I will attend.',
    }).status_code == 200
    assert any(row['payload']['title'] == 'Meeting confirmed'
               for row in operator.get(base + '/admin/vendors/1').json()['records'])
    assert second.get(base + '/records', params={'kind': 'message'}).json()['items'] == []
    assert operator.post(base + '/admin/vendors/1/messages', json={
        'title': 'Meeting agenda', 'details': 'Please bring your capacity estimates.',
    }).status_code == 200
    assert first.get(base + '/records', params={'kind': 'message'}).json()['items'][0]['payload']['title'] == 'Meeting agenda'
    assert first.post(base + '/files/document', json={
        'name': 'optional.pdf', 'content': 'JVBERi0xLjQK', 'document_type': 'certificates',
    }).status_code == 200
    assert first.get(base + '/me').json()['onboarding']['approved']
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
    assert manager.get(f'{base}/admin/files/{queued_revision}').status_code == 404
    assert manager.get(f'{base}/admin/records/{catalog_upload.json()["id"]}').status_code == 403
    assert manager.post(base + '/admin/vendors/1/review', json={
        'revision_id': queued_revision, 'decision': 'Approved', 'reason': 'Catalog file',
    }).status_code == 403
    assert first.get(f'{base}/files/{queued_revision}').content == b'Product,Category\nBox,Corrugated\n'
    review_url = base + '/admin/vendors/1/review'
    review = {'revision_id': queued_revision, 'decision': 'Approved', 'reason': 'Catalog reviewed'}
    assert first.post(review_url, json=review).status_code == 401
    assert operator.post(review_url, json=review).status_code == 200
    uploaded = first.get(f'{base}/records/{catalog_upload.json()["id"]}/history').json()['items'][0]
    assert uploaded['decision'] == 'Approved'
    queue_url = f'{base}/admin/vendors/1/catalogs/{queued_revision}/queue'
    queued = operator.post(queue_url)
    assert queued.status_code == 200 and queued.json()['duplicate'] is False
    assert operator.post(queue_url).json() == {'id': queued.json()['id'], 'duplicate': True}
    original = catalog_upload.json()
    replacement_payload = {
        'name': 'updated-catalog.csv', 'content': base64.b64encode(b'Product,Category\nMailer,Carton\n').decode(),
        'replaces_record_id': original['id'], 'expected_revision_id': queued_revision,
    }
    assert second.post(base + '/files/catalog', json=replacement_payload).status_code == 404
    assert second.get(f'{base}/records/{original["id"]}').status_code == 404
    replacement = first.post(base + '/files/catalog', json=replacement_payload)
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()['id'] == original['id'] and replacement.json()['revision_id'] != queued_revision
    assert first.post(base + '/files/catalog', json=replacement_payload).status_code == 409
    assert operator.post(queue_url).status_code == 404
    history = first.get(f'{base}/records/{original["id"]}/history').json()['items']
    assert [r['payload']['title'] for r in history] == ['updated-catalog.csv', 'supplier-catalog.csv']
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE catalog_jobs SET status='Needs Review' WHERE id=?", (queued.json()['id'],))
    outdated = operator.post('/api/v1/catalog/imports/' + queued.json()['id'] + '/review', json={
        'action': 'publish', 'ids': [1], 'note': 'Test stale source',
    })
    assert outdated.status_code == 409 and 'replaced this catalog' in outdated.json()['detail']
    current_queue = f'{base}/admin/vendors/1/catalogs/{replacement.json()["revision_id"]}/queue'
    assert operator.post(current_queue).status_code == 200
    assert first.get(base + '/records', params={'kind': 'catalog'}).json()['items'][0]['import']['status'] == 'Queued'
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
    assert active_cards() == []
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    assert operator.post(base + '/admin/vendors/1/review', json={'revision_id': monitored['id'], 'decision': 'Approved', 'reason': 'Reconfirmation reviewed'}).status_code == 200
    assert operator.get(base + '/admin/summary').json()['available_pieces'] == 190
    assert active_cards() == []
    assert operator.post(listing_url, json=publish).status_code == 409
    current = operator.get(listing_url).json()
    publish.update(expected_revision_id=current['revision_id'], expected_approval_id=current['approval_id'])
    assert operator.post(listing_url, json=publish).status_code == 200
    assert active_cards()[0]['reference'] != card['reference']
    weighted = first.post(base + '/records/stock', json={
        **stock, 'unit': 'kg', 'length_mm': None, 'width_mm': None, 'height_mm': None, 'cbm_per_1000': 2.5,
    })
    assert weighted.status_code == 200, weighted.text
    assert operator.post(review_url, json={**review, 'revision_id': weighted.json()['revision_id']}).status_code == 200
    with portal.connection() as conn:
        weighted_offer = inventory.offers(conn, SimpleNamespace(fresh_days=7))[0]
        assert weighted_offer['verified'] and weighted_offer['unit'] == weighted_offer['price_unit'] == 'kg'
        assert weighted_offer['dimensions_mm'] is None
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
    replacement = first.post(base + '/files/document', json={
        'name': 'updated.pdf', 'content': 'JVBERi0xLjUK', 'document_type': 'registration',
    })
    assert replacement.status_code == 200
    state = first.get(base + '/me').json()['onboarding']
    assert not state['approved'] and state['status'] == 'Ready to submit'
    assert operator.get(base + '/admin/summary').json()['verified_suppliers'] == 0
    assert active_cards() == []
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    assert operator.post(review_url, json={**review, 'revision_id': doc['revision_id']}).status_code == 409
    assert manager.post(review_url, json=decision).status_code == 409
    assert other_manager.post(review_url, json=decision).status_code == 404
    assert first.post(base + '/records/stock', json={**stock, 'quantity': 180}).json()['revision_id'] != lot['revision_id']
    assert operator.get(base + '/admin/inventory').json()['total'] == 0
    with portal.connection() as conn:
        assert not inventory.offers(conn, SimpleNamespace(fresh_days=7))[0]['verified']
    assert len(first.get(f'{base}/records/{lot["id"]}/history').json()['items']) == 4
    assert second.get(f'{base}/records/{lot["id"]}/history').status_code == 404
    load_stock = first.get(f'{base}/records/{lot["id"]}').json()
    assert first.post(base + '/records/stock', json={**stock, 'expected_revision_id': lot['revision_id']}).status_code == 409
    withdrawal = {'expected_revision_id': load_stock['revision_id']}
    withdraw_url = f'{base}/stock/{lot["id"]}/withdraw'
    assert second.post(withdraw_url, json=withdrawal).status_code == 404
    assert first.post(withdraw_url, json=withdrawal).status_code == 200
    assert first.get(f'{base}/records/{lot["id"]}').json()['payload']['quantity'] == 0
    assert public.post(base + '/forgot-password', json={'email': 'existing@example.test'}).status_code == 200
    reset = {'token': tokens[-1], 'password': 'replacement-password-2026'}
    assert public.post(base + '/reset-password', json=reset).status_code == 200
    assert public.post(base + '/reset-password', json=reset).status_code == 400
    assert first.get(base + '/me').status_code == 401
    assert first.post(base + '/login', json={'email': 'existing@example.test', 'password': reset['password']}).status_code == 200
    assert operator.post(base + '/admin/vendors/1/suspension', json={'suspended': True, 'reason': 'Test'}).status_code == 200
    assert first.get(base + '/me').status_code == 401

    # Seed the account state left by a registration before the checklist rollout.
    legacy_email = 'legacy@example.test'
    created = operator.post(base + '/admin/link', json={'company': 'Legacy Factory', 'email': legacy_email})
    assert created.status_code == 200, created.text
    legacy_vendor = created.json()['vendor_id']
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""
            UPDATE supplier_profiles
            SET password_hash=(SELECT password_hash FROM supplier_profiles WHERE vendor_id=?),
                email_verified_at='2026-01-01'
            WHERE vendor_id=?
        """, (discovered, legacy_vendor))
    legacy = TestClient(app)
    assert legacy.post(base + '/login', json={'email': legacy_email, 'password': password}).status_code == 200
    company = legacy.post(base + '/records/company', json={
        'key': 'profile', 'title': 'Legacy Factory', 'country': 'Pakistan',
        'city': 'Lahore', 'facility_address': 'Industrial Estate',
    })
    legacy_doc = legacy.post(base + '/files/document', json={'name': 'legacy.pdf', 'content': 'JVBERi0xLjQK'})
    for record in (legacy_doc, company):
        assert record.status_code == 200, record.text
        assert operator.post(f'{base}/admin/vendors/{legacy_vendor}/review', json={
            'revision_id': record.json()['revision_id'], 'decision': 'Approved', 'reason': 'Historical review',
        }).status_code == 200
    profile = legacy.get(base + '/me').json()
    assert profile['verification'] == 'Approved' and not profile['onboarding']['required']
