from base64 import b64encode
import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.buyer_rfq import customer_quotes, deal_threads, portal, storage
from agents.buyer_intent.sources import buyer_access
from core.db import connection


def test_private_thread_assignment_and_appointment_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with connection() as conn:
        conn.executescript("""
            CREATE TABLE buyers(id INTEGER PRIMARY KEY);
            CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER,name TEXT);
            CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
        """)
        for i, role in enumerate(('admin', 'sales', 'finance', 'supplier_manager'), 1):
            conn.execute('INSERT INTO users VALUES(?,?,?,1,?)', (i, f'{role}@example.test', role, role))
            conn.execute("INSERT INTO sessions VALUES(?,?,'2099-01-01')", (portal.digest(role), i))
    storage.migrate(connection)
    app = FastAPI()
    app.include_router(portal.router)
    app.include_router(deal_threads.staff_router)
    anonymous = TestClient(app)
    admin, sales, finance, manager = (TestClient(app, cookies={'cp_session': role}) for role in
                                      ('admin', 'sales', 'finance', 'supplier_manager'))

    portal_path = '/api/v1/buyer-portal'

    def signup(email):
        data = {'company': 'Test buyer', 'email': email, 'country': 'US'}
        assert sales.post(portal_path + '/staff/invitations', json=data).status_code == 403
        response = manager.post(portal_path + '/staff/invitations', json=data)
        assert response.status_code == 201
        password = 'test-passphrase-2026'
        setup = {'token': response.json()['token'], 'password': password}
        assert anonymous.post(portal_path + '/setup', json=setup).status_code == 201
        response = anonymous.post(portal_path + '/login', json={'email': email, 'password': password})
        assert response.status_code == 200
        return {'Authorization': 'Bearer ' + response.json()['token']}

    buyer = signup('buyer@example.test')
    other = signup('other@example.test')
    assert anonymous.post(portal_path + '/cart', headers=buyer, json={
        'product': 'Custom carton', 'material': 'Kraft', 'dimensions_mm': [300, 250, 100], 'quantity': 10,
    }).status_code == 201
    result = anonymous.post(portal_path + '/requests', headers=buyer, json={
        'request_key': str(uuid4()), 'delivery_location': '12 Wharf Road, New York, US',
        'message': 'Can we meet?', 'contact': 'meeting',
    })
    assert result.status_code == 201, result.text
    rfq = result.json()['rfq_id']
    own = portal_path + '/requests/' + rfq
    inbox = '/api/v1/buyer-rfq/deal-threads'
    staff = inbox + '/' + rfq
    assert anonymous.get(own, headers=other).status_code == 404
    assert anonymous.get(own).status_code == 401
    assert sales.get(staff).status_code == 404
    assert finance.get(inbox).status_code == 403
    assert sales.post(staff + '/assignment', json={'user_id': 2}).status_code == 403
    assert admin.post(staff + '/assignment', json={'user_id': 2}).status_code == 200
    assert sales.get(inbox).json()['items'][0]['id'] == rfq
    assert manager.get(inbox).json()['items'] == []

    note = {'action_key': str(uuid4()), 'text': 'Please bring the box specification.'}
    message = sales.post(staff + '/messages', json=note)
    assert message.status_code == 201, message.text
    assert sales.post(staff + '/messages', json=note).json() == message.json()
    assert anonymous.get(own, headers=buyer).json()['events'][0]['payload']['text'] == note['text']
    assert anonymous.post(own + '/messages', headers=buyer, json={
        'text': 'I will bring it.', 'action_key': str(uuid4()),
    }).status_code == 201
    assert sales.get(staff).json()['events'][-1]['payload']['text'] == 'I will bring it.'

    slot = {'action_key': str(uuid4()), 'method': 'meeting', 'starts_at': '2099-02-01T17:00:00Z',
            'duration': 30, 'note': 'Review specifications'}
    requested = anonymous.post(own + '/appointments', headers=buyer, json=slot)
    assert requested.status_code == 201
    confirmed = {**slot, 'action_key': str(uuid4()), 'expected_id': requested.json()['id'],
                 'link': 'https://meet.example.test/example'}
    assert sales.post(staff + '/appointments', json={**confirmed, 'link': 'http://meet.example.test/example'}).status_code == 422
    approved = sales.post(staff + '/appointments', json=confirmed)
    assert approved.status_code == 201, approved.text
    current = anonymous.get(own, headers=buyer).json()['appointment']
    assert current['kind'] == 'appointment_confirmed' and current['payload']['link'] == confirmed['link']
    assert anonymous.post(own + '/appointments', headers=buyer, json={
        **slot, 'action_key': str(uuid4()), 'expected_id': approved.json()['id'],
    }).status_code == 409
    assert sales.post(staff + '/appointments', json={
        **confirmed, 'action_key': str(uuid4()), 'starts_at': '2099-02-02T17:00:00Z',
    }).status_code == 409
    moved = sales.post(staff + '/appointments', json={
        **confirmed, 'action_key': str(uuid4()), 'expected_id': approved.json()['id'], 'starts_at': '2099-02-02T17:00:00Z',
    })
    assert moved.status_code == 201
    assert sales.post(staff + '/appointments/cancel', json={
        'action_key': str(uuid4()), 'expected_id': moved.json()['id'], 'note': 'Buyer asked to cancel',
    }).status_code == 201
    assert anonymous.get(own, headers=buyer).json()['appointment']['kind'] == 'appointment_cancelled'
    assert admin.post(staff + '/assignment', json={'user_id': 4}).status_code == 200
    assert sales.get(staff).status_code == 404
    assert manager.get(staff).json()['rfq_id'] == rfq
    content = b'%PDF-1.4\n%%EOF'
    document_id = str(uuid4())
    document = {'id': document_id, 'name': 'specification.pdf', 'content': b64encode(content).decode()}
    assert anonymous.post(own + '/documents', headers=other, json=document).status_code == 404
    assert anonymous.post(own + '/documents', headers=buyer, json=document).status_code == 201
    assert anonymous.post(own + '/documents', headers=buyer, json=document).status_code == 201
    assert sales.get(staff + '/documents/' + document_id).status_code == 404
    assert anonymous.get(own + '/documents/' + document_id, headers=other).status_code == 404
    assert manager.get(staff + '/documents/' + document_id).content == content
    assert anonymous.get(own + '/documents/' + document_id, headers=buyer).headers['content-disposition'].startswith('attachment')
    update = {'status': 'In transit', 'tracking_reference': 'SHIP-100', 'expected_date': '2099-04-05'}
    assert sales.post(staff + '/delivery', json=update).status_code == 404
    assert manager.post(staff + '/delivery', json=update).status_code == 201
    visible = anonymous.get(own, headers=buyer).json()
    assert visible['delivery'][0]['tracking_reference'] == 'SHIP-100'
    assert [item['id'] for item in visible['documents']] == [document_id]
    with connection() as conn:
        conn.execute('INSERT INTO buyers VALUES (10)')
        conn.execute('UPDATE buyer_rfq_workflow SET buyer_id=10 WHERE rfq_id=?', (rfq,))
        scoped_actor = {'id': 4, 'role': 'supplier_manager'}
        assert buyer_access(conn, 10, scoped_actor, rfq)
        assert not buyer_access(conn, 10, scoped_actor)
        assert not buyer_access(conn, 11, scoped_actor, rfq)

    with connection() as conn:
        conn.executescript("""
          CREATE TABLE export_records(id INTEGER PRIMARY KEY,kind TEXT,payload TEXT,status TEXT,fingerprint TEXT);
          CREATE TABLE buyer_match_shortlists(id INTEGER PRIMARY KEY,job_id INTEGER);
          CREATE TABLE buyer_match_jobs(id INTEGER PRIMARY KEY,requirement_id INTEGER);
          CREATE TABLE buyer_match_requirements(id INTEGER PRIMARY KEY,source_id TEXT,source_type TEXT,payload TEXT,source_key TEXT);
          INSERT INTO buyer_match_shortlists VALUES(1,1);
          INSERT INTO buyer_match_jobs VALUES(1,1);
        """)
        conn.execute("INSERT INTO buyer_match_requirements VALUES (1,?,'rfq',?,'1:0')", ('RFQ-other', '{"product":"Buyer Carton"}'))
        conn.execute("INSERT INTO export_records VALUES(1,'freight',?,'Verified','freight-proof')", (json.dumps({
            'valid_until': '2099-02-04', 'shipment': {'product': 'Confidential Supplier Carton', 'quantity': 10,
                'delivery_location': '12 Wharf Road, New York, US', 'incoterm': 'DAP', 'shipment_date': '2099-02-03'},
        }),))
        conn.execute("INSERT INTO export_records VALUES(2,'sales',?,'Approved','export-proof')", (json.dumps({
            'draft': {'shortlist_id': 1, 'freight_id': 1, 'currency': 'USD', 'margin': '10',
                      'supplier': {'supplier': 'Private Supplier', 'source': 'Private invoice', 'currency': 'USD',
                                   'unit_price': '9.25', 'moq': 1, 'valid_until': '2099-02-04'}},
            'approval': {'minimum_margin': '9'}, 'amounts': {'selling_price': '112.00', 'total_seller_cost': '100.80'},
        }),))
    monkeypatch.setattr(customer_quotes.quotes, 'sales_blockers', lambda *_: [])
    action = {'export_id': 2}
    assert manager.post(staff + '/quote', json=action).status_code == 403
    assert admin.post(staff + '/quote', json=action).status_code == 409
    with connection() as conn:
        conn.execute('UPDATE buyer_match_requirements SET source_id=?', (rfq,))
    monkeypatch.setenv('CARDBOARD_QUOTE_PILOT', '1')
    assert admin.post(staff + '/quote', json=action).status_code == 409
    monkeypatch.setenv('CARDBOARD_QUOTE_PILOT', '0')
    published = admin.post(staff + '/quote', json=action)
    assert published.status_code == 201, published.text
    ref = published.json()['reference']
    exposed = anonymous.get(own, headers=buyer).json()['quote']
    assert exposed['payload']['product'] == 'Buyer Carton' and exposed['payload']['total'] == '112.00'
    assert set(exposed['payload']) == {'product', 'quantity', 'unit', 'delivery_location', 'incoterm',
                                      'ship_date', 'currency', 'total', 'valid_until'}
    reply = own + f'/quote/{ref}/reply'
    assert anonymous.post(reply, headers=other, json={'response': 'accepted'}).status_code == 404
    monkeypatch.setattr(customer_quotes.quotes, 'sales_blockers', lambda *_: ['Invalidated shortlist'])
    assert anonymous.post(reply, headers=buyer, json={'response': 'accepted'}).status_code == 409
    monkeypatch.setattr(customer_quotes.quotes, 'sales_blockers', lambda *_: [])
    assert anonymous.post(reply, headers=buyer, json={'response': 'accepted'}).status_code == 200
    assert manager.get(staff).json()['quote']['response'] == 'accepted'

    with connection() as conn:
        conn.execute("INSERT INTO buyer_match_requirements VALUES(2,?,'rfq',?,'1:1')",
                     (rfq, '{"product":"Buyer Mailer"}'))
        conn.execute('INSERT INTO buyer_match_jobs VALUES(2,2)')
        conn.execute('INSERT INTO buyer_match_shortlists VALUES(2,2)')
        conn.execute("""INSERT INTO export_records
            SELECT 3,kind,payload,status,'same-line-proof' FROM export_records WHERE id=2""")
        conn.execute("""INSERT INTO export_records
            SELECT 4,kind,json_set(payload,'$.draft.shortlist_id',2),status,'other-line-proof'
            FROM export_records WHERE id=2""")
        conn.execute("""INSERT INTO export_records
            SELECT 5,kind,payload,status,'revised-line-proof' FROM export_records WHERE id=4""")
    assert admin.post(staff + '/quote', json={'export_id': 3}).status_code == 409
    other_quote = admin.post(staff + '/quote', json={'export_id': 4})
    assert other_quote.status_code == 201, other_quote.text
    other_ref = other_quote.json()['reference']
    visible = {quote['reference']: quote for quote in anonymous.get(own, headers=buyer).json()['quotes']}
    assert visible[ref]['response'] == 'accepted'
    assert visible[other_ref]['payload']['product'] == 'Buyer Mailer'
    assert anonymous.post(own + f'/quote/{other_ref}/reply', headers=buyer,
                          json={'response': 'declined'}).status_code == 200
    assert {quote['response'] for quote in manager.get(staff).json()['quotes']} == {'accepted', 'declined'}
    revision = admin.post(staff + '/quote', json={'export_id': 5})
    assert revision.status_code == 201, revision.text
    assert admin.post(staff + '/quote', json={'export_id': 5}).json() == revision.json()
    assert admin.post(staff + '/quote', json={'export_id': 4}).status_code == 409
    assert anonymous.post(own + f'/quote/{other_ref}/reply', headers=buyer,
                          json={'response': 'accepted'}).status_code == 404
    assert {quote['reference'] for quote in manager.get(staff).json()['quotes']} == {ref, revision.json()['reference']}
