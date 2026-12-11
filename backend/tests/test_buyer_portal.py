import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.buyer_rfq import portal, storage
from core.db import connection


def test_direct_requests_create_owned_reviewable_rfqs(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with connection() as conn:
        conn.executescript("""
            CREATE TABLE buyers(id INTEGER PRIMARY KEY);
            CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,role TEXT,active INTEGER);
            CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
            INSERT INTO users VALUES(1,'manager@example.test','supplier_manager',1);
        """)
        conn.execute("INSERT INTO sessions VALUES(?,1,'2099-01-01')", (portal.digest('manager'),))
    storage.migrate(connection)
    app = FastAPI()
    app.include_router(portal.router)
    client = TestClient(app)
    password = 'buyer-testing-only-2026'
    base = '/api/v1/buyer-portal'
    manager = TestClient(app, cookies={'cp_session': 'manager'})

    def register(email):
        details = {'company': 'Buyer Company', 'country': 'US', 'email': email}
        assert client.post(base + '/register', json={**details, 'password': password}).status_code == 410
        assert client.post(base + '/staff/invitations', json=details).status_code == 401
        response = manager.post(base + '/staff/invitations', json=details)
        assert response.status_code == 201, response.text
        token = response.json()['token']
        with connection() as conn:
            assert conn.execute('SELECT digest FROM buyer_portal_invitations WHERE email=?',
                                (email,)).fetchone()[0] == portal.digest(token)
        setup = {'token': token, 'password': password}
        assert client.post(base + '/setup', json=setup).status_code == 201
        assert client.post(base + '/setup', json=setup).status_code == 400
        response = client.post(base + '/login', json={'email': email, 'password': password})
        assert response.status_code == 200
        return {'Authorization': 'Bearer ' + response.json()['token']}

    buyer = register('buyer@example.test')
    other = register('other@example.test')
    with connection() as conn:
        account_id = conn.execute('SELECT id FROM buyer_portal_accounts WHERE email=?',
                                  ('buyer@example.test',)).fetchone()[0]
        conn.execute('INSERT INTO buyer_portal_cart(account_id,payload) VALUES(?,?)',
                     (account_id, json.dumps({'product': 'Archived item', 'quantity': 5})))
    assert client.get(base + '/account').status_code == 401
    assert client.post(base + '/login', json={'email': 'buyer@example.test', 'password': password}).status_code == 200
    retired_cart = {'product': 'Custom carton', 'material': 'Kraft',
                    'dimensions_mm': [400, 300, 200], 'quantity': 20}
    assert client.post(base + '/cart', headers=buyer, json=retired_cart).status_code == 410
    assert client.delete(base + '/cart/1', headers=buyer).status_code == 410
    request = {'request_key': '550e8400-e29b-41d4-a716-446655440000',
               'delivery_location': '12 Wharf Road, New York, US', 'message': 'Call after 2 pm', 'contact': 'call',
               'specification': {'product': 'Custom carton', 'material': 'Kraft',
                                 'dimensions_mm': [400, 300, 200], 'quantity': 20}}
    assert client.post(base + '/requests', json=request).status_code == 401
    assert client.post(base + '/requests', headers=buyer, json={
        **request, 'request_key': '550e8400-e29b-41d4-a716-446655440009', 'specification': None,
    }).status_code == 422
    invalid = {**request, 'specification': {**request['specification'], 'dimensions_mm': [0, 300, 200]}}
    assert client.post(base + '/requests', headers=buyer, json=invalid).status_code == 422
    submitted = client.post(base + '/requests', headers=buyer, json=request)
    assert submitted.status_code == 201, submitted.text
    ident = submitted.json()['rfq_id']
    assert client.post(base + '/requests', headers=buyer, json=request).json()['rfq_id'] == ident
    basic = client.post(base + '/requests', headers=buyer, json={
        **request, 'request_key': '550e8400-e29b-41d4-a716-446655440001',
        'specification': {'product': 'Mailer box'}, 'message': 'Please advise on dimensions and stock.',
    })
    assert basic.status_code == 201, basic.text
    assert client.get(base + '/account', headers=other).json()['requests'] == []
    view = client.get(base + '/account', headers=buyer).json()
    assert 'cart' not in view
    assert {entry['id'] for entry in view['requests']} == {ident, basic.json()['rfq_id']}
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM buyer_rfqs').fetchone()[0] == 2
        assert conn.execute('SELECT count(*) FROM buyer_portal_cart WHERE account_id=?', (account_id,)).fetchone()[0] == 1
        assert conn.execute('SELECT user_id FROM buyer_portal_request_staff WHERE rfq_id=?', (ident,)).fetchone()[0] == 1
        assert 'Call after 2 pm' in conn.execute('SELECT raw_message FROM buyer_rfqs WHERE id=?', (ident,)).fetchone()[0]
        draft, status = conn.execute('SELECT draft_json,status FROM buyer_rfq_extractions WHERE rfq_id=?', (ident,)).fetchone()
        assert status == 'Review Required'
        assert json.loads(draft)['line_items'][0]['dimensions'] == {'length_mm': 400.0, 'width_mm': 300.0, 'height_mm': 200.0}
        draft = conn.execute('SELECT draft_json FROM buyer_rfq_extractions WHERE rfq_id=?',
                             (basic.json()['rfq_id'],)).fetchone()[0]
        line = json.loads(draft)['line_items'][0]
        assert line['dimensions'] == {} and line['quantity'] is None
    assert client.post(base + '/logout', headers=buyer).status_code == 200
    assert client.get(base + '/account', headers=buyer).status_code == 401
