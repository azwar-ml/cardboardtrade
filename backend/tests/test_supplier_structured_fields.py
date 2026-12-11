"""Structured product and stock fields, company-approval vendor fill, related titles, and supplier access rows in the Outbox."""
import datetime as dt
import re
import sqlite3
from contextlib import closing

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.supplier_discovery import portal
from agents.supplier_discovery.workspace import enrich, parse_text_spec
from agents.supplier_stock_monitor import drafts
from tests.test_supplier_workspace_flow import BASE, ONBOARDING_PROFILE, PASSWORD, build, complete_checklist


def signed_in_supplier(app, monkeypatch, vendor=1, email='existing@example.test'):
    admin, supplier = TestClient(app, cookies={'cp_session': 'admin'}), TestClient(app)
    tokens = []
    monkeypatch.setattr(portal, 'deliver', lambda payload, identifier, auth: tokens.append(re.search(r'token=([A-Za-z0-9_-]+)', payload['text'])[1]) or {'id': 'ref-' + identifier, 'status': 'Delivered'})
    assert admin.post(f'{BASE}/admin/invitations', json={'vendor_id': vendor}).status_code == 200
    assert TestClient(app).post(f'{BASE}/register', json={'token': tokens[0], 'password': PASSWORD}).status_code == 200
    assert supplier.post(f'{BASE}/login', json={'email': email, 'password': PASSWORD}).status_code == 200
    return admin, supplier, tokens


def test_structured_fields_company_fill_and_related_titles(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO discovery_leads(company,linked_vendor_id,country) VALUES('Existing',1,'Pakistan')")
    admin, supplier, _ = signed_in_supplier(app, monkeypatch)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    later = (dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=30)).isoformat()
    company = supplier.post(f'{BASE}/records/company', json={'key': 'profile', 'title': 'Existing Supplier', 'country': 'Pakistan', 'city': 'Karachi', 'facility_address': 'Plot 5, Industrial Estate', **ONBOARDING_PROFILE}).json()
    product = supplier.post(f'{BASE}/records/product', json={
        'key': 'sku-9', 'title': 'Mailer', 'category': 'Mailer boxes', 'material': 'Kraft', 'board_build': 'K150/T125/K150', 'flute': 'E',
        'gsm': 425, 'ply': 3, 'length': 30, 'width': 20, 'height': 10, 'dim_unit': 'cm'}).json()
    stored = supplier.get(f'{BASE}/records', params={'kind': 'product'}).json()['items'][0]['payload']
    assert stored['length_mm'] == 300 and stored['height_mm'] == 100 and stored['dim_unit'] == 'cm' and stored['board_build'] == 'K150/T125/K150'
    assert supplier.post(f'{BASE}/records/product', json={'key': 'bad2', 'title': 'Bad two', 'dim_unit': 'ft'}).status_code == 422
    lot_body = {'key': 'lot-9', 'title': 'Mailer lot', 'parent_id': product['id'], 'quantity': 2000, 'moq': 100, 'price': '1.20', 'currency': 'USD',
                'valid_until': later, 'confirmed': today, 'availability': 'Ready stock', 'warehouse': 'Lahore', 'evidence': 'Count sheet',
                'unit': 'pieces', 'weight_kg': 45, 'weight_basis': 'per_1000', 'cbm_per_1000': 3.5, 'lead_days': 5}
    lot = supplier.post(f'{BASE}/records/stock', json=lot_body).json()
    # volume must come from carton size or CBM per 1000
    without_volume = {k: v for k, v in lot_body.items() if k != 'cbm_per_1000'} | {'key': 'lot-10'}
    assert supplier.post(f'{BASE}/records/stock', json=without_volume).status_code == 422
    documents = complete_checklist(supplier)
    # D4: the vendor row has a city but no address. Approval fills only the blank one.
    for item in (*documents, company, product, lot):
        assert admin.post(f'{BASE}/admin/vendors/1/review', json={'revision_id': item['revision_id'], 'decision': 'Approved', 'reason': 'ok'}).status_code == 200
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('SELECT city,address FROM vendors WHERE id=1').fetchone() == ('Lahore', 'Plot 5, Industrial Estate')
    activity = admin.get(f'{BASE}/admin/vendors/1').json()['activity']
    assert any('address filled from approved company profile' in event['action'] for event in activity)
    assert not any(event['action'].startswith('Vendor city') for event in activity)
    # related records show titles and statuses, not "unknown"
    related = admin.get(f'{BASE}/admin/records/{lot["id"]}').json()['related']
    assert related['parent']['title'] == 'Mailer' and related['parent']['status'] == 'approved'
    assert related['company']['title'] == 'Existing Supplier' and related['documents'][0]['title'] == 'sample.pdf'
    # D5: structured values and CBM per 1000 reach the Virtual Inventory
    row = admin.get(f'{BASE}/admin/inventory').json()['items'][0]
    assert row['board_build'] == 'K150/T125/K150' and row['flute'] == 'E' and row['gsm'] == 425 and row['spec_source'] == 'structured'
    assert row['unit'] == 'pieces' and row['dimensional_cbm'] == 7.0 and row['volume_basis'] == 'supplier CBM per 1000'
    assert row['weight_kg_per_unit'] == 0.045


def test_old_payloads_still_enrich_and_units_are_respected():
    old = {'quantity': 100, 'length_mm': 100, 'width_mm': 200, 'height_mm': 300, 'confirmed': '2026-12-01', 'valid_until': '2027-01-01',
           'product': 'Heavy RSC 5-ply 150 gsm K150/T125/K150 B-flute', 'product_info': {'category': 'Cartons'}}
    result = enrich(dict(old))
    assert (result['gsm'], result['ply'], result['board_build'], result['flute']) == (150, 5, 'K150/T125/K150', 'B')
    assert result['spec_source'] == 'text' and result['unit'] == 'pieces' and result['dimensional_cbm'] == 0.6
    structured = enrich({**old, 'product_info': {'gsm': 300, 'ply': 3}})
    assert structured['gsm'] == 300 and structured['ply'] == 3 and structured['spec_source'] == 'structured'
    weighed = enrich({**old, 'unit': 'tonnes', 'quantity': 2})
    assert weighed['total_weight_kg'] == 2000.0 and weighed['dimensional_cbm'] == 0.0
    assert parse_text_spec('nothing useful here') == {}


def test_outbox_lists_supplier_access_without_tokens(tmp_path, monkeypatch):
    app, path = build(tmp_path, monkeypatch)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO discovery_leads(company,linked_vendor_id,country) VALUES('Existing',1,'Pakistan')")
    admin, _, tokens = signed_in_supplier(app, monkeypatch)
    monkeypatch.setattr(drafts, 'connection', portal.connection)
    outbox = FastAPI()
    outbox.include_router(drafts.router)
    outbox.dependency_overrides[drafts.admin] = lambda: {'id': 1}
    with portal.connection() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS email_approvals(id INTEGER PRIMARY KEY,status TEXT,snapshot TEXT)')
        conn.execute('CREATE TABLE IF NOT EXISTS email_send_attempts(id INTEGER PRIMARY KEY,approval_id INTEGER,provider_id TEXT)')
        stored = [dict(r) for r in conn.execute('SELECT id,digest FROM supplier_access_tokens')]
    body = TestClient(outbox).get('/api/v1/stock/drafts/outbox/list').json()
    rows = body['supplier_access']
    assert len(rows) == 1 and rows[0]['type'] == 'Supplier access' and rows[0]['purpose'] == 'Invitation'
    assert rows[0]['recipient'] == 'e***@example.test' and rows[0]['provider_reference'] is True and rows[0]['status'] == 'Accepted'
    text = str(body)
    assert tokens[0] not in text and stored[0]['digest'] not in text and stored[0]['id'] not in text and 'existing@example.test' not in text
    filtered = TestClient(outbox).get('/api/v1/stock/drafts/outbox/list', params={'status': 'Failed'}).json()
    assert filtered['supplier_access'] == []
