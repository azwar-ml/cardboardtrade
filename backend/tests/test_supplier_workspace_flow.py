"""Admin workspace endpoints for the supplier pages: enquiries, invitations, verification, inventory, directory."""
import datetime as dt
import re
import sqlite3
from contextlib import closing

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.supplier_discovery import onboarding, portal, portal_migration

BASE = '/api/v1/supplier-portal'
APPS = '/api/v1/supplier-onboarding'
ADMIN_TOKEN = '8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918'  # sha256('admin'), as in test_supplier_portal
PASSWORD = 'workspace-pass-2026'


def build(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.delenv('SUPPLIER_EMAIL_MODE', raising=False)
    monkeypatch.setenv('STOCK_EMAIL_MODE', 'mock')
    monkeypatch.setenv('SUPPLIER_PUBLIC_URL', 'http://127.0.0.1:3121')
    path = tmp_path / 'trade.db'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,email TEXT,role TEXT,active INTEGER);
          CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
          CREATE TABLE vendors(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT,email TEXT,phone TEXT,website TEXT,
             status TEXT,am_user_id INTEGER,product_lines TEXT,created_at TEXT,legal_name TEXT,city TEXT,address TEXT,business_type TEXT);
          CREATE TABLE discovery_leads(id INTEGER PRIMARY KEY,company TEXT,email TEXT,linked_vendor_id INTEGER,country TEXT,source_type TEXT,discovered_at TEXT);
          INSERT INTO users VALUES(1,'Admin One','admin@example.test','admin',1);
          INSERT INTO users VALUES(2,'Sales One','sales@example.test','sales',1);
          INSERT INTO sessions VALUES('%s',1,'2099-01-01');
          INSERT INTO vendors VALUES(1,'EXIST','Existing Supplier','existing@example.test','','','active',NULL,'[]','2026-01-01',NULL,'Lahore',NULL,'manufacturer');
        """ % ADMIN_TOKEN)
    portal_migration.migrate(path)
    app = FastAPI()
    app.include_router(portal.router)
    app.include_router(onboarding.router)
    return app, path


ONBOARDING_PROFILE = {
    'registration': 'QA-REG', 'tax_registration': 'QA-NTN', 'representative': 'Fixture contact',
    'phone': '03001234567', 'operating_since': '2000-01-01',
}


def upload_checklist(client):
    documents = []
    for document_type in ('registration', 'tax', 'authority', 'facility', 'history', 'bank'):
        response = client.post(f'{BASE}/files/document', json={
            'name': 'sample.pdf', 'content': 'JVBERi0xLjQK', 'document_type': document_type,
        })
        assert response.status_code == 200, response.text
        documents.append(response.json())
    return documents


def complete_checklist(client):
    documents = upload_checklist(client)
    response = client.post(f'{BASE}/onboarding/submit')
    assert response.status_code == 200, response.text
    return documents


def apply(client, company, email, phone='03001234567'):
    response = client.post(f'{APPS}/applications', json={
        'company': company, 'representative': 'Test Person', 'email': email, 'phone': phone, 'address': 'Industrial Estate',
        'city': 'Lahore', 'country': 'Pakistan', 'business_type': 'Manufacturer', 'categories': 'Cartons'})
    assert response.status_code == 201
    return response.json()['id']


def test_application_workspace(tmp_path, monkeypatch):
    app, _ = build(tmp_path, monkeypatch)
    admin, public = TestClient(app, cookies={'cp_session': 'admin'}), TestClient(app)
    first = apply(admin, 'Workspace Alpha', 'alpha@example.test')
    second = apply(admin, 'Workspace Alpha Ltd', 'alpha@example.test', '03007654321')
    listing = admin.get(f'{APPS}/applications').json()
    assert listing['total'] == 2 and listing['counts'] == {'Enquiry received': 2} and listing['duplicates'] == 1
    assert admin.get(f'{APPS}/applications', params={'status': 'Approved'}).json()['items'] == []
    assert admin.get(f'{APPS}/applications', params={'status': 'Nonsense'}).status_code == 422
    assert [row['company'] for row in admin.get(f'{APPS}/applications', params={'q': 'Ltd'}).json()['items']] == ['Workspace Alpha Ltd']
    detail = admin.get(f'{APPS}/applications/{second}').json()
    assert detail['similar'][0]['id'] == first and 'same email' in detail['similar'][0]['reasons']
    assert {'id': 1, 'name': 'Existing Supplier'} not in detail['reviewers']
    # reviewer and notes
    assert admin.post(f'{APPS}/applications/{first}/assign', json={'user_id': 2}).status_code == 422  # sales cannot review
    assert admin.post(f'{APPS}/applications/{first}/assign', json={'user_id': 1}).status_code == 200
    assert admin.post(f'{APPS}/applications/{first}/review', json={'action': 'Note', 'reason': 'Called the owner'}).status_code == 200
    assert admin.post(f'{APPS}/applications/{first}/review', json={'action': 'More information requested', 'reason': ' '}).status_code == 422
    assert admin.post(f'{APPS}/applications/{first}/review', json={'action': 'More information requested', 'reason': 'Send NTN'}).status_code == 200
    detail = admin.get(f'{APPS}/applications/{first}').json()
    assert detail['application']['status'] == 'More information requested' and detail['application']['assigned_name'] == 'Admin One'
    assert [h['action'] for h in detail['history']][:3] == ['More information requested', 'Note', 'Reviewer assigned']
    assert admin.post(f'{APPS}/applications/{second}/review', json={'action': 'Rejected', 'reason': 'Duplicate'}).status_code == 200
    # public callers and sales sessions see nothing
    assert public.get(f'{APPS}/applications').status_code == 401
    assert public.post(f'{APPS}/applications', json={}).status_code == 401
    assert public.post(f'{APPS}/applications/{first}/assign', json={'user_id': 1}).status_code == 401


def test_invitation_workspace_uses_mock_outbox(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    admin, public = TestClient(app, cookies={'cp_session': 'admin'}), TestClient(app)
    application = apply(admin, 'Invite Me Ltd', 'invite@example.test')
    target = {'application_id': application}
    blocked = admin.post(f'{BASE}/admin/invitations/preview', json=target).json()
    assert blocked['blockers'] and blocked['mode'] == 'mock'
    assert admin.post(f'{BASE}/admin/invitations', json=target).status_code == 409  # not approved yet
    admin.post(f'{APPS}/applications/{application}/review', json={'action': 'Approved', 'reason': 'ok'})
    eligible = [i for i in admin.get(f'{BASE}/admin/invitations/eligible').json()['items'] if i['application_id'] == application]
    assert eligible and eligible[0]['blocker'] is None
    preview = admin.post(f'{BASE}/admin/invitations/preview', json=target).json()
    assert preview['blockers'] == [] and preview['will_open_account'] and 'token=' not in preview['body']
    sent = admin.post(f'{BASE}/admin/invitations', json=target)
    assert sent.status_code == 200 and sent.json()['mode'] == 'mock' and sent.json()['outbox_file']
    outbox = tmp_path / 'outbox' / 'stock-monitor' / sent.json()['outbox_file']
    mail = outbox.read_text().replace('=\n', '').replace('=3D', '=')
    token = re.search(r'token=([A-Za-z0-9_-]{43})', mail)[1]
    listing = admin.get(f'{BASE}/admin/invitations').json()
    assert listing['counts'] == {'sent': 1} and listing['items'][0]['channel'] == 'mock outbox'
    detail = admin.get(f'{BASE}/admin/invitations/{sent.json()["id"]}').json()
    assert [e['action'] for e in detail['events']][:2] == ['Access email written to mock outbox', 'Access email submitted']
    # resend replaces the old link, which then stops working
    again = admin.post(f'{BASE}/admin/invitations', json={**target, 'resend': True}).json()
    assert public.post(f'{BASE}/register', json={'token': token, 'password': PASSWORD}).status_code == 400
    states = {row['id']: row['state'] for row in admin.get(f'{BASE}/admin/invitations').json()['items']}
    assert states[sent.json()['id']] == 'revoked' and states[again['id']] == 'sent'
    vendor_id = again['vendor_id']
    assert admin.post(f'{BASE}/admin/vendors/{vendor_id}/invitations/{again["id"]}/revoke').status_code == 200
    assert admin.get(f'{BASE}/admin/invitations', params={'state': 'revoked'}).json()['total'] == 2
    assert admin.get(f'{BASE}/admin/invitations', params={'state': 'bogus'}).status_code == 422
    assert public.get(f'{BASE}/admin/invitations').status_code == 401


def test_manager_creates_single_use_manual_invitation(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    with closing(sqlite3.connect(path)) as conn, conn:
        for user_id, token in ((3, 'assigned-manager'), (4, 'other-manager')):
            conn.execute("INSERT INTO users VALUES(?,?,?,'supplier_manager',1)",
                         (user_id, token, token + '@example.test'))
            conn.execute("INSERT INTO sessions VALUES(?,?,'2099-01-01')", (portal.digest(token), user_id))
    manager = TestClient(app, cookies={'cp_session': 'assigned-manager'})
    other_manager = TestClient(app, cookies={'cp_session': 'other-manager'})
    admin = TestClient(app, cookies={'cp_session': 'admin'})
    supplier = TestClient(app)

    def unexpected_email(*_args):
        raise AssertionError('Manual invitations must never send an email')

    monkeypatch.setattr(portal, 'deliver', unexpected_email)
    email = 'manager-invite@example.test'
    result = manager.post(f'{BASE}/admin/managed-suppliers', json={
        'company': 'Manager Supplier', 'email': email, 'city': 'Lahore',
        'address': 'Industrial Estate', 'evidence': 'Reviewed company registration',
    })
    assert result.status_code == 201, result.text
    vendor = result.json()['vendor_id']
    invite_url = f'{BASE}/admin/vendors/{vendor}/invite'
    payload = {'delivery': 'manual'}
    assert supplier.post(invite_url, json=payload).status_code == 401
    assert other_manager.post(invite_url, json=payload).status_code == 403
    result = manager.post(invite_url, json=payload)
    assert result.status_code == 200, result.text
    invitation = result.json()
    link = re.fullmatch(r'http://127\.0\.0\.1:3121/supplier/register\?token=([A-Za-z0-9_-]{43})', invitation['invitation_url'])
    assert link and invitation['mode'] == 'manual'
    token = link[1]
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('SELECT digest,provider_id FROM supplier_access_tokens WHERE id=?',
                            (invitation['id'],)).fetchone() == (portal.digest(token), None)
    pending = admin.get(f'{BASE}/admin/invitations', params={'state': 'pending'}).json()['items']
    assert len(pending) == 1 and pending[0]['channel'] == 'manual link'
    assert 'invitation_url' not in pending[0]
    assert manager.post(invite_url, json=payload).status_code == 409
    setup = {'token': token, 'password': PASSWORD}
    assert supplier.post(f'{BASE}/register', json=setup).status_code == 200
    assert supplier.post(f'{BASE}/register', json=setup).status_code == 400
    credentials = {'email': email, 'password': PASSWORD}
    assert supplier.post(f'{BASE}/login', json=credentials).status_code == 200
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET status='blocked' WHERE id=?", (vendor,))
    assert supplier.post(f'{BASE}/login', json=credentials).status_code == 401


def test_verification_inventory_and_directory(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    admin = TestClient(app, cookies={'cp_session': 'admin'})
    one, two = TestClient(app), TestClient(app)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO vendors VALUES(2,'SECOND','Second Supplier','second@example.test','','','active',NULL,'[]','2026-01-02',NULL,'Karachi',NULL,'converter')")
        conn.execute("INSERT INTO vendors VALUES(3,'THIRD','Third Supplier','third@example.test','','','active',NULL,'[]','2026-01-03',NULL,'Dubai',NULL,'converter')")
        conn.execute("INSERT INTO vendors VALUES(4,'FOURTH','Fourth Supplier','fourth@example.test','','','new',NULL,'[]','2026-01-04',NULL,'Lahore',NULL,'converter')")
        conn.execute("INSERT INTO vendors VALUES(5,'FIFTH','Fifth Supplier','fifth@example.test','','','active',NULL,'[]','2026-01-05',NULL,'Lahore',NULL,'converter')")
        conn.executemany("INSERT INTO discovery_leads(company,linked_vendor_id,country) VALUES(?,?,?)",
                         [('Existing', 1, 'Pakistan'), ('Second', 2, 'Pakistan'), ('Third', 3, 'United Arab Emirates'), ('Fourth', 4, 'Pakistan')])
    # OQ-054: only admin-approved (active) suppliers with Pakistan evidence can be invited.
    for vendor, reason in ((3, 'Only Pakistani'), (4, 'approved by an admin'), (5, 'no evidence')):
        response = admin.post(f'{BASE}/admin/invitations', json={'vendor_id': vendor})
        assert response.status_code == 409 and reason in response.json()['detail'], (vendor, response.text)
        assert reason in admin.post(f'{BASE}/admin/invitations/preview', json={'vendor_id': vendor}).json()['blockers'][0]
    eligible = {i['vendor_id']: i['blocker'] for i in admin.get(f'{BASE}/admin/invitations/eligible').json()['items']}
    assert 4 not in eligible and 'Only Pakistani' in eligible[3] and eligible[2] is None
    for vendor, client, email in ((1, one, 'existing@example.test'), (2, two, 'second@example.test')):
        tokens = []
        monkeypatch.setattr(portal, 'deliver', lambda payload, identifier, auth, tokens=tokens: tokens.append(re.search(r'token=([A-Za-z0-9_-]+)', payload['text'])[1]) or {'id': 'test-' + identifier, 'status': 'Test accepted'})
        assert admin.post(f'{BASE}/admin/invitations', json={'vendor_id': vendor}).status_code == 200
        assert TestClient(app).post(f'{BASE}/register', json={'token': tokens[0], 'password': PASSWORD}).status_code == 200
        assert client.post(f'{BASE}/login', json={'email': email, 'password': PASSWORD}).status_code == 200
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    later = (dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=30)).isoformat()
    company = one.post(f'{BASE}/records/company', json={'key': 'profile', 'title': 'Existing Supplier', 'country': 'Pakistan', 'city': 'Lahore', 'facility_address': 'Industrial Estate', **ONBOARDING_PROFILE}).json()
    product = one.post(f'{BASE}/records/product', json={'key': 'sku', 'title': 'Mailer', 'category': 'Mailer boxes', 'material': 'Kraft', 'gsm': 180, 'ply': 5}).json()
    stock = one.post(f'{BASE}/records/stock', json={'key': 'lot', 'title': 'Mailer lot', 'parent_id': product['id'], 'quantity': 900, 'moq': 100, 'price': '1.50',
                     'currency': 'USD', 'valid_until': later, 'confirmed': today, 'length_mm': 300, 'width_mm': 200, 'height_mm': 100, 'warehouse': 'Lahore',
                     'availability': 'Ready stock', 'evidence': 'Counted', 'lead_days': 5}).json()
    documents = complete_checklist(one)
    doc = documents[0]
    queue = admin.get(f'{BASE}/admin/verification').json()
    assert queue['by_kind'] == {'company': 1, 'document': 6, 'product': 1, 'catalog': 0, 'stock': 1} and queue['assignments_enabled']
    assert admin.get(f'{BASE}/admin/verification', params={'kind': 'stock'}).json()['total'] == 1
    assert admin.get(f'{BASE}/admin/verification', params={'q': 'nomatch'}).json()['total'] == 0
    # the stock lot explains why it is not verified yet, and AI/other paths never verify it
    before = admin.get(f'{BASE}/admin/records/{stock["id"]}').json()
    assert before['verified'] is False and [c['label'] for c in before['checks'] if not c['ok']][:2] == ['Company profile approved', 'At least one business document approved']
    assert admin.get(f'{BASE}/admin/inventory').json()['total'] == 0
    assert admin.post(f'{BASE}/admin/records/{stock["id"]}/assign', json={'user_id': 2}).status_code == 422
    assert admin.post(f'{BASE}/admin/records/{stock["id"]}/assign', json={'user_id': 1}).status_code == 200
    assert admin.get(f'{BASE}/admin/records/{stock["id"]}').json()['assignment']['assigned_name'] == 'Admin One'
    assert admin.post(f'{BASE}/admin/vendors/1/review', json={'revision_id': stock['revision_id'], 'decision': 'Approved', 'reason': 'x'}).status_code == 409
    for item in (*documents, company, product, stock):
        assert admin.post(f'{BASE}/admin/vendors/1/review', json={'revision_id': item['revision_id'], 'decision': 'Approved', 'reason': 'Reviewed'}).status_code == 200
    assert admin.get(f'{BASE}/admin/records/{stock["id"]}').json()['verified'] is True
    lots = admin.get(f'{BASE}/admin/inventory').json()
    assert lots['total'] == 1 and lots['items'][0]['category'] == 'Mailer boxes' and lots['items'][0]['gsm'] == 180
    assert lots['items'][0]['freshness'] == 'fresh' and lots['summary']['pieces'] == 900
    # Live acceptance 2026-12-02: portal stock is verified only once an admin has activated the supplier, and the
    # portal company + document approvals (D-006) are enough identity evidence for that activation.
    from types import SimpleNamespace
    from agents.operations import legacy
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET status='onboarding' WHERE id=1")
    waiting = admin.get(f'{BASE}/admin/records/{stock["id"]}').json()
    assert waiting['verified'] is False and admin.get(f'{BASE}/admin/inventory').json()['total'] == 0
    assert 'Supplier activated by an admin (status active)' in [c['label'] for c in waiting['checks'] if not c['ok']]
    with closing(sqlite3.connect(path)) as conn:
        conn.row_factory = sqlite3.Row
        assert legacy.portal_qualified(conn, 1, SimpleNamespace(name='Existing Supplier', legal_name=''))
        assert not legacy.portal_qualified(conn, 1, SimpleNamespace(name='Someone Else Ltd', legal_name=''))
        assert not legacy.portal_qualified(conn, 2, SimpleNamespace(name='Second Supplier', legal_name=''))
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("UPDATE vendors SET status='active' WHERE id=1")
    assert admin.get(f'{BASE}/admin/inventory').json()['total'] == 1
    # 2026-12-02: the Admin's portal review is identity evidence for PORTAL stock, and email monitoring is not
    # required for it. Monitored (email) stock keeps the old rules (owner to confirm: OQ-053).
    from agents.supplier_stock_monitor import domain
    from agents.supplier_discovery.storage import connection as shared
    with shared() as conn:
        # this fixture has only the portal schema: add the empty tables the eligibility rule reads
        conn.execute('CREATE TABLE IF NOT EXISTS stock_policies(vendor_id INTEGER PRIMARY KEY, enabled INTEGER, excluded INTEGER DEFAULT 0, opted_out INTEGER DEFAULT 0)')
        conn.execute('CREATE TABLE IF NOT EXISTS discovery_leads(id INTEGER PRIMARY KEY, country TEXT, linked_vendor_id INTEGER)')
        conn.execute('CREATE TABLE IF NOT EXISTS qualification_jobs(id INTEGER PRIMARY KEY, lead_id INTEGER, kind TEXT, status TEXT, review_status TEXT, report TEXT)')
        monitored = domain.eligibility(conn, 1)
        portal_rules = domain.eligibility(conn, 1, portal_stock=True)
    assert 'Monitoring is not enabled' in monitored and any('Agent #2' in r for r in monitored)
    assert 'Monitoring is not enabled' not in portal_rules and not any('Agent #2' in r for r in portal_rules)
    assert not any('portal account or company verification' in r for r in portal_rules)
    assert admin.get(f'{BASE}/admin/inventory', params={'category': 'kraft'}).json()['total'] == 1
    assert admin.get(f'{BASE}/admin/inventory', params={'category': 'glass'}).json()['total'] == 0
    assert admin.get(f'{BASE}/admin/inventory', params={'freshness': 'expiring'}).json()['total'] == 0
    assert admin.get(f'{BASE}/admin/verification', params={'status': 'approved'}).json()['total'] == 9
    # a changed submission needs a new review and drops out of verified inventory
    one.post(f'{BASE}/records/stock', json={'key': 'lot', 'title': 'Mailer lot', 'parent_id': product['id'], 'quantity': 800, 'moq': 100, 'price': '1.50',
             'currency': 'USD', 'valid_until': later, 'confirmed': today, 'length_mm': 300, 'width_mm': 200, 'height_mm': 100, 'warehouse': 'Lahore',
             'availability': 'Ready stock', 'evidence': 'Recount'})
    after = admin.get(f'{BASE}/admin/inventory').json()
    assert after['total'] == 0 and after['summary']['awaiting_review'] == 1
    # directory and profile
    directory = admin.get(f'{BASE}/admin/directory', params={'verification': 'verified'}).json()
    assert [row['name'] for row in directory['items']] == ['Existing Supplier'] and directory['summary']['total'] == 5
    assert admin.get(f'{BASE}/admin/directory', params={'portal': 'active', 'sort': 'recent'}).json()['total'] == 2
    profile = admin.get(f'{BASE}/admin/vendors/1/profile').json()
    assert profile['facts']['verification'] == 'verified' and profile['documents'][0]['decision'] == 'Approved' and 'Mailer boxes' in profile['categories']
    # supplier isolation: the other supplier cannot read or file anything of the first one
    assert two.get(f'{BASE}/records').json()['items'] == []
    assert two.get(f'{BASE}/files/{doc["revision_id"]}').status_code == 404
    assert two.get(f'{BASE}/records/{stock["id"]}/history').status_code == 404
    assert two.get(f'{BASE}/admin/records/{stock["id"]}').status_code == 401
    assert two.get(f'{BASE}/admin/directory').status_code == 401
    # admin-only inline preview of the PDF
    inline = admin.get(f'{BASE}/admin/files/{doc["revision_id"]}', params={'inline': True})
    assert inline.status_code == 200 and inline.headers['content-type'] == 'application/pdf' and inline.headers['content-security-policy'] == 'sandbox'
    assert one.get(f'{BASE}/files/{doc["revision_id"]}').headers['content-type'] == 'application/octet-stream'


def test_migration_tops_up_assignment_table(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute('DROP TABLE supplier_review_assignments')
    admin = TestClient(app, cookies={'cp_session': 'admin'})
    assert admin.get(f'{BASE}/admin/verification').json()['assignments_enabled'] is False
    assert admin.post(f'{BASE}/admin/records/1/assign', json={'user_id': 1}).status_code == 503
    assert portal_migration.migrate(path) is not None
    assert portal_migration.migrate(path) is None
    assert admin.get(f'{BASE}/admin/verification').json()['assignments_enabled'] is True
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute('DROP TABLE supplier_buyer_listings')
    public = TestClient(app)
    assert public.get(f'{BASE}/public/buyer-listings').status_code == 410
    backup = portal_migration.migrate(path)
    assert backup is not None and portal_migration.migrate(path) is None
    assert public.get(f'{BASE}/public/buyer-listings').status_code == 410
    with closing(sqlite3.connect(backup)) as snapshot, closing(sqlite3.connect(path)) as migrated:
        assert snapshot.execute('SELECT * FROM vendors').fetchall() == migrated.execute('SELECT * FROM vendors').fetchall()
