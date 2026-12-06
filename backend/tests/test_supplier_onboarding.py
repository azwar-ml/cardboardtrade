import sqlite3
from contextlib import closing

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.supplier_discovery import onboarding, storage


def test_application_review_preserves_existing_data(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    path = storage.database_path()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT, role TEXT, active INTEGER);
          CREATE TABLE sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires_at TEXT);
          CREATE TABLE enquiries(id TEXT PRIMARY KEY);
          INSERT INTO users VALUES(1,'admin@example.test','admin',1),(2,'sales@example.test','sales',1);
          INSERT INTO sessions VALUES('8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918',1,'2099-01-01'),('e04eb29020eaa961e99d3162635e9fe9585c5a1121bd88784c1378aa8837195c',2,'2099-01-01');
          INSERT INTO enquiries VALUES('existing-buyer-enquiry');
        """)
    onboarding.migrate(path)
    onboarding.migrate(path)
    backups = list(tmp_path.glob('trade.db.pre-supplier-onboarding-*.bak'))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as conn:
        assert conn.execute('SELECT id FROM enquiries').fetchall() == [('existing-buyer-enquiry',)]
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_applications'").fetchone()

    app = FastAPI()
    app.include_router(onboarding.router)
    base = '/api/v1/supplier-onboarding/applications'
    body = dict(company='Example Packaging', representative='Test Operator', email='orders@example.test',
                phone='03001234567', address='Test Industrial Estate', city='Lahore', country='Pakistan',
                business_type='Manufacturer', categories='Corrugated boxes')
    with TestClient(app) as public, TestClient(app, cookies={'cp_session': 'admin'}) as admin, TestClient(app, cookies={'cp_session': 'sales'}) as sales:
        assert public.post(base, json=body).status_code == 401
        assert admin.post(base, json={**body, 'phone': 'invalid'}).status_code == 422
        assert admin.post(base, json={**body, 'country': 'United States'}).status_code == 422
        first = admin.post(base, json=body)
        second = admin.post(base, json={**body, 'phone': '+923001234567'})
        assert first.status_code == second.status_code == 201
        first_id = first.json()['id']
        second_id = second.json()['id']
        assert public.get(base).status_code == 401
        assert sales.get(f'{base}/{first_id}').status_code == 403
        assert admin.get(f'{base}/{second_id}').json()['application']['duplicate_of'] == first_id
        assert admin.get(base, params={'q': 'nonexistent'}).json()['items'] == []
        review = f'{base}/{first_id}/review'
        assert sales.post(review, json={'action': 'Contacted', 'reason': 'Called'}).status_code == 403
        assert admin.post(review, json={'action': 'Contacted', 'reason': 'Called'}).status_code == 200
        assert admin.post(review, json={'action': 'Assign to me', 'reason': 'Follow-up'}).status_code == 200
        result = admin.get(f'{base}/{first_id}').json()
        assert result['application']['status'] == 'Contacted'
        assert result['application']['assigned_to'] == 1
        assert [row['action'] for row in result['history']] == ['Assign to me', 'Contacted', 'Enquiry received']
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('SELECT id FROM enquiries').fetchall() == [('existing-buyer-enquiry',)]
