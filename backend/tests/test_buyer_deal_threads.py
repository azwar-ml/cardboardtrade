from base64 import b64encode
from datetime import date
import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.buyer_rfq import customer_quotes, deal_threads, finance as billing, portal, shipments, storage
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
    app.include_router(billing.router)
    app.include_router(shipments.router)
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
    }).status_code == 410
    result = anonymous.post(portal_path + '/requests', headers=buyer, json={
        'request_key': str(uuid4()), 'delivery_location': '12 Wharf Road, New York, US',
        'message': 'Can we meet?', 'contact': 'meeting',
        'specification': {'product': 'Custom carton', 'material': 'Kraft',
                          'dimensions_mm': [300, 250, 100], 'quantity': 10},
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
    assert visible['documents'][0]['decision'] is None
    review = staff + '/documents/' + document_id + '/review'
    decision = {'decision': 'changes_requested', 'note': 'Please include the final artwork.'}
    assert anonymous.post(review, headers=buyer, json=decision).status_code == 401
    assert finance.post(review, json=decision).status_code == 403
    assert sales.post(review, json=decision).status_code == 403
    assert manager.post(review, json={**decision, 'note': ' '}).status_code == 422
    assert admin.post(staff + '/documents/' + str(uuid4()) + '/review', json=decision).status_code == 404
    assert admin.post(staff + '/assignment', json={'user_id': 2}).status_code == 200
    assert manager.post(review, json=decision).status_code == 404
    assert sales.get(staff).status_code == 200
    assert sales.post(review, json=decision).status_code == 403
    assert admin.post(staff + '/assignment', json={'user_id': 4}).status_code == 200
    changes = manager.post(review, json=decision)
    assert changes.status_code == 201, changes.text
    assert manager.post(review, json={'decision': 'approved'}).status_code == 409
    reviewed = anonymous.get(own, headers=buyer).json()['documents'][0]
    assert reviewed['decision'] == 'changes_requested' and reviewed['review_note'] == decision['note']
    assert 'staff_id' not in reviewed and 'content' not in reviewed
    assert anonymous.get(own, headers=other).status_code == 404
    accepted = admin.post(review, json={'decision': 'approved', 'expected_review_id': changes.json()['id']})
    assert accepted.status_code == 201
    assert anonymous.get(own, headers=buyer).json()['documents'][0]['decision'] == 'approved'
    delivered = {'status': 'Delivered', 'tracking_reference': 'SHIP-100'}
    assert manager.post(staff + '/delivery', json=delivered).status_code == 422
    assert manager.post(staff + '/delivery', json={**delivered, 'proof_document_id': document_id}).status_code == 422
    assert manager.post(staff + '/delivery', json={**delivered, 'proof_document_id': str(uuid4())}).status_code == 422
    proof_id = str(uuid4())
    proof_name = 'proof-of-delivery.pdf'
    proof = {**document, 'id': proof_id, 'name': proof_name}
    assert manager.post(staff + '/documents', json=proof).status_code == 201
    assert manager.post(staff + '/delivery', json={**update, 'proof_document_id': proof_id}).status_code == 422
    assert len(anonymous.get(own, headers=buyer).json()['delivery']) == 1
    assert sales.post(staff + '/delivery', json={**delivered, 'proof_document_id': proof_id}).status_code == 404
    assert manager.post(staff + '/delivery', json={**delivered, 'proof_document_id': proof_id}).status_code == 201
    timeline = anonymous.get(own, headers=buyer).json()['delivery']
    assert [item['status'] for item in timeline] == ['Delivered', 'In transit']
    assert (timeline[0]['proof_document_id'], timeline[0]['proof_document_name']) == (proof_id, proof_name)
    assert timeline[1]['proof_document_id'] is None
    assert anonymous.get(own + '/documents/' + proof_id, headers=buyer).content == content
    assert anonymous.get(own + '/documents/' + proof_id, headers=other).status_code == 404
    with connection() as conn:
        assert [tuple(row) for row in conn.execute(
            'SELECT decision,staff_id FROM buyer_portal_document_reviews WHERE document_id=? ORDER BY id',
            (document_id,))] == [('changes_requested', 4), ('approved', 1)]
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
        conn.execute("INSERT INTO export_records VALUES(11,'provider',?,'Approved','provider-proof')",
                     (json.dumps({'legal_name': 'Internal forwarder'}),))
        conn.execute("INSERT INTO export_records VALUES(1,'freight',?,'Verified','freight-proof')", (json.dumps({
            'provider_id': 11, 'quoted_at': '2025-01-01', 'valid_until': '2099-02-04',
            'charges': [{'category': 'delivery', 'payer': 'seller'}],
            'shipment': {'product': 'Confidential Supplier Carton', 'quantity': 10, 'mode': 'sea_lcl',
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
    ledger = '/api/v1/buyer-rfq/finance/quotes'
    quote_ledger = ledger + '/' + ref
    invoice = {'number': 'INV-TEST-123', 'issued_on': '2025-01-01', 'due_on': '2025-02-01'}
    assert finance.get(ledger).json() == {'items': [], 'has_more': False}
    assert finance.post(quote_ledger + '/invoice', json=invoice).status_code == 404
    assert anonymous.post(reply, headers=other, json={'response': 'accepted'}).status_code == 404
    monkeypatch.setattr(customer_quotes.quotes, 'sales_blockers', lambda *_: ['Invalidated shortlist'])
    assert anonymous.post(reply, headers=buyer, json={'response': 'accepted'}).status_code == 409
    monkeypatch.setattr(customer_quotes.quotes, 'sales_blockers', lambda *_: [])
    assert anonymous.post(reply, headers=buyer, json={'response': 'accepted'}).status_code == 200
    assert manager.get(staff).json()['quote']['response'] == 'accepted'

    for denied in (manager, sales):
        assert denied.get(ledger).status_code == 403
        assert denied.post(quote_ledger + '/invoice', json=invoice).status_code == 403
    assert anonymous.get(quote_ledger, headers=buyer).status_code == 401
    assert finance.get(ledger).json()['items'][0]['reference'] == ref
    payment = {'action_key': str(uuid4()), 'reference': 'BANK-001', 'amount': '45.10', 'received_on': '2025-01-02'}
    assert finance.post(quote_ledger + '/payments', json=payment).status_code == 409
    assert finance.post(quote_ledger + '/invoice', json={**invoice, 'due_on': '2024-12-31'}).status_code == 422
    recorded = finance.post(quote_ledger + '/invoice', json=invoice)
    assert recorded.status_code == 201, recorded.text
    assert admin.post(quote_ledger + '/invoice', json=invoice).json() == recorded.json()
    assert admin.post(quote_ledger + '/invoice', json={**invoice, 'number': 'INV-OTHER'}).status_code == 409
    assert finance.post(quote_ledger + '/payments', json={**payment, 'amount': '45.102'}).status_code == 422
    assert sales.post(quote_ledger + '/payments', json=payment).status_code == 403
    receipt = finance.post(quote_ledger + '/payments', json=payment)
    assert receipt.status_code == 201, receipt.text
    assert finance.post(quote_ledger + '/payments', json=payment).json() == receipt.json()
    assert finance.post(quote_ledger + '/payments', json={**payment, 'action_key': str(uuid4())}).status_code == 409
    assert finance.post(quote_ledger + '/payments', json={**payment, 'amount': '42.00'}).status_code == 409
    summary = finance.get(quote_ledger).json()
    assert summary['invoice']['total'] == '112.00' and summary['invoice']['currency'] == 'USD'
    assert summary['invoice']['paid'] == '45.10' and summary['invoice']['balance'] == '66.90'
    assert 'Private Supplier' not in json.dumps(summary)
    final_payment = {**payment, 'action_key': str(uuid4()), 'reference': 'BANK-002', 'amount': '66.90'}
    assert finance.post(quote_ledger + '/payments', json={**final_payment, 'amount': '66.91'}).status_code == 422
    assert finance.post(quote_ledger + '/payments', json=final_payment).status_code == 201
    assert finance.get(quote_ledger).json()['invoice']['balance'] == '0.00'
    reverse = quote_ledger + f"/payments/{receipt.json()['id']}/reverse"
    correction = {'reason': 'Receipt assigned to the wrong invoice.'}
    assert manager.post(reverse, json=correction).status_code == 403
    assert finance.post(reverse, json=correction).status_code == 200
    assert finance.post(reverse, json=correction).status_code == 200
    assert finance.post(quote_ledger + '/payments', json=payment).json() == receipt.json()
    restored = admin.get(quote_ledger).json()
    assert restored['invoice']['balance'] == '45.10'
    assert restored['payments'][-1]['reversal_reason'] == correction['reason']
    assert 'INV-TEST-123' not in anonymous.get(own, headers=buyer).text
    assert 'BANK-001' not in manager.get(staff).text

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

    booking_url = staff + '/shipments'
    booking = {'quote_reference': ref, 'origin_hub': 'Port Qasim', 'booking_number': 'PRIVATE-HBL-01',
               'confirmed_on': date.today().isoformat(), 'evidence_reference': 'Internal carrier confirmation'}
    assert finance.post(booking_url, json=booking).status_code == 403
    assert sales.post(booking_url, json=booking).status_code == 404
    assert manager.post(booking_url, json={**booking, 'quote_reference': revision.json()['reference']}).status_code == 404
    assert manager.post(booking_url, json={**booking, 'origin_hub': 'Karachi airport'}).status_code == 422
    assert manager.post(booking_url, json={**booking, 'confirmed_on': '2025-01-01'}).status_code == 422
    with connection() as conn:
        conn.execute("""UPDATE export_records SET payload=json_set(payload,'$.shipment.delivery_location','Wrong door')
            WHERE id=1""")
    assert manager.post(booking_url, json=booking).status_code == 409
    with connection() as conn:
        conn.execute("""UPDATE export_records SET payload=json_set(payload,'$.shipment.delivery_location',?)
            WHERE id=1""", ('12 Wharf Road, New York, US',))
    created = manager.post(booking_url, json=booking)
    assert created.status_code == 201, created.text
    assert admin.post(booking_url, json=booking).json() == created.json()
    assert admin.post(booking_url, json={**booking, 'booking_number': 'OTHER-BOOKING'}).status_code == 409
    assert manager.post(staff + '/delivery', json={'status': 'In transit'}).status_code == 422
    assert manager.post(staff + '/delivery', json={'status': 'In transit', 'shipment_reference': ref}).status_code == 409
    milestone = {'shipment_reference': ref, 'handoff_reference': 'Private control', 'tracking_reference': 'BUYER-REF'}
    assert manager.post(staff + '/delivery', json={**milestone, 'status': 'Delayed'}).status_code == 422
    assert manager.post(staff + '/delivery', json={**milestone, 'status': 'Delayed', 'note': 'Pickup rescheduled'}).status_code == 201
    assert manager.post(staff + '/delivery', json={**milestone, 'status': 'Picked up', 'handoff_reference': ''}).status_code == 422
    for stage in ('Picked up', 'Export cleared', 'In transit', 'Arrived at destination'):
        assert manager.post(staff + '/delivery', json={**milestone, 'status': stage}).status_code == 201
    assert manager.post(staff + '/delivery', json={**milestone, 'status': 'Out for delivery'}).status_code == 409
    release = {**milestone, 'status': 'Released at destination'}
    assert manager.post(staff + '/delivery', json=release).status_code == 422
    assert manager.post(staff + '/delivery', json={**release, 'carrier_release_reference': 'Private release'}).status_code == 201
    assert manager.post(staff + '/delivery', json={**milestone, 'status': 'Out for delivery'}).status_code == 201
    assert manager.post(staff + '/delivery', json={'shipment_reference': ref, 'status': 'Delivered'}).status_code == 422
    assert manager.post(staff + '/delivery', json={
        'shipment_reference': ref, 'status': 'Delivered', 'proof_document_id': proof_id,
    }).status_code == 201
    staff_booking = manager.get(staff).json()['shipments'][0]
    assert staff_booking['provider_name'] == 'Internal forwarder' and staff_booking['stage'] == 'Delivered'
    assert staff_booking['next_stage'] is None
    assert any(item['carrier_release_reference'] == 'Private release' for item in staff_booking['handoffs'])
    buyer_view = anonymous.get(own, headers=buyer).json()
    assert 'shipments' not in buyer_view
    booked_timeline = [item for item in buyer_view['delivery'] if item['shipment_reference'] == ref]
    assert [item['status'] for item in reversed(booked_timeline)] == [
        'Booked', 'Delayed', 'Picked up', 'Export cleared', 'In transit', 'Arrived at destination',
        'Released at destination', 'Out for delivery', 'Delivered',
    ]
    assert not any(private in json.dumps(buyer_view) for private in (
        'Private release', 'Private control', 'PRIVATE-HBL-01', 'Internal forwarder', 'Internal carrier confirmation',
    ))
