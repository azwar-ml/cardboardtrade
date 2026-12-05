import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.buyer_rfq import portal, storage
from core.db import connection


def test_buyer_quote_cart_creates_owned_reviewable_rfq(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with connection() as conn:
        conn.execute('CREATE TABLE buyers(id INTEGER PRIMARY KEY)')
    storage.migrate(connection)
    app = FastAPI()
    app.include_router(portal.router)
    client = TestClient(app)
    password = 'buyer-testing-only-2026'

    def register(email):
        response = client.post('/api/v1/buyer-portal/register', json={
            'company': 'Buyer Company', 'country': 'US', 'email': email, 'password': password,
        })
        assert response.status_code == 201, response.text
        return {'Authorization': 'Bearer ' + response.json()['token']}

    base = '/api/v1/buyer-portal'
    buyer = register('buyer@example.test')
    other = register('other@example.test')
    assert client.get(base + '/account').status_code == 401
    assert client.post(base + '/login', json={'email': 'buyer@example.test', 'password': password}).status_code == 200
    available = {'CP-FFFFFFFFFFFF'}
    monkeypatch.setattr(portal, 'visible_cards', lambda _db, ref: (
        [{'title': 'Shipping carton', 'size_mm': [300, 250, 100], 'ply': 3, 'gsm': 300}] if ref in available else []))
    assert client.post(base + '/cart', headers=buyer, json={'reference': 'CP-FFFFFFFFFFFF', 'quantity': 4}).status_code == 201
    assert client.post(base + '/cart', headers=buyer, json={
        'product': 'Custom carton', 'material': 'Kraft', 'dimensions_mm': [400, 300, 200], 'quantity': 20,
    }).status_code == 201
    view = client.get(base + '/account', headers=buyer).json()
    assert len(view['cart']) == 2
    assert client.get(base + '/account', headers=other).json()['cart'] == []
    assert client.delete(base + '/cart/' + str(view['cart'][0]['id']), headers=other).status_code == 404

    request = {'request_key': '550e8400-e29b-41d4-a716-446655440000',
               'delivery_location': '12 Wharf Road, New York, US', 'message': 'Call after 2 pm', 'contact': 'call'}
    available.clear()
    assert client.post(base + '/requests', headers=buyer, json=request).status_code == 409
    available.add('CP-FFFFFFFFFFFF')
    submitted = client.post(base + '/requests', headers=buyer, json=request)
    assert submitted.status_code == 201, submitted.text
    ident = submitted.json()['rfq_id']
    assert client.post(base + '/requests', headers=buyer, json=request).json()['rfq_id'] == ident
    assert client.get(base + '/account', headers=other).json()['requests'] == []
    view = client.get(base + '/account', headers=buyer).json()
    assert view['cart'] == [] and view['requests'][0]['id'] == ident
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM buyer_rfqs').fetchone()[0] == 1
        assert 'Call after 2 pm' in conn.execute('SELECT raw_message FROM buyer_rfqs').fetchone()[0]
        draft, status = conn.execute('SELECT draft_json,status FROM buyer_rfq_extractions').fetchone()
        assert status == 'Review Required'
        assert json.loads(draft)['line_items'][1]['dimensions'] == {'length_mm': 400.0, 'width_mm': 300.0, 'height_mm': 200.0}
    assert client.post(base + '/logout', headers=buyer).status_code == 200
    assert client.get(base + '/account', headers=buyer).status_code == 401
