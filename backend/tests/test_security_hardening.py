import sqlite3
from contextlib import closing
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.supplier_discovery import onboarding, storage
from agents.supplier_stock_monitor import drafts
from core.auth import client_ip, session_hash, session_user


def _users(conn):
    conn.executescript("""
      CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, email TEXT, role TEXT, active INTEGER);
      CREATE TABLE sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires_at TEXT);
      INSERT INTO users VALUES(1,'A','a@example.test','admin',1),(2,'S','s@example.test','sales',0);
    """)


def test_session_lookup_uses_hash_only():
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    _users(conn)
    conn.execute('INSERT INTO sessions VALUES(?,1,?)', (session_hash('secret'), '2099-01-01'))
    conn.execute("INSERT INTO sessions VALUES('legacy-plain',1,'2099-01-01')")
    conn.execute('INSERT INTO sessions VALUES(?,2,?)', (session_hash('inactive'), '2099-01-01'))
    conn.execute('INSERT INTO sessions VALUES(?,1,?)', (session_hash('old'), '2000-01-01'))
    row = session_user(conn, 'secret', ('id', 'name', 'email', 'role'))
    assert row['role'] == 'admin' and row['name'] == 'A'
    assert session_user(conn, 'legacy-plain') is None  # old plaintext rows stop matching
    assert session_user(conn, session_hash('secret')) is None  # the stored hash is not a valid cookie
    assert session_user(conn, 'inactive') is None
    assert session_user(conn, 'old') is None
    assert session_user(conn, None) is None and session_user(conn, '') is None
    assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0] == 4  # nothing deleted


def test_client_ip_header_only_when_trusted(monkeypatch):
    request = SimpleNamespace(client=SimpleNamespace(host='10.0.0.1'), headers={'x-cardboard-client-ip': '203.0.113.9'})
    monkeypatch.delenv('CARDBOARD_TRUST_CLIENT_IP_HEADER', raising=False)
    assert client_ip(request) == '10.0.0.1'
    monkeypatch.setenv('CARDBOARD_TRUST_CLIENT_IP_HEADER', '1')
    assert client_ip(request) == '203.0.113.9'
    request.headers = {}
    assert client_ip(request) == '10.0.0.1'


def test_onboarding_limit_is_per_visitor(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('CARDBOARD_TRUST_CLIENT_IP_HEADER', '1')
    path = storage.database_path()
    with closing(sqlite3.connect(path)) as conn, conn:
        _users(conn)
        conn.execute('CREATE TABLE enquiries(id TEXT PRIMARY KEY)')
        conn.execute("INSERT INTO sessions VALUES(?,1,'2099-01-01')", (session_hash('admin'),))
    onboarding.migrate(path)
    app = FastAPI()
    app.include_router(onboarding.router)
    base = '/api/v1/supplier-onboarding/applications'

    def body(n):
        return dict(company=f'Company {n}', representative='Op', email=f'o{n}@example.test', phone=f'0300123{n:04d}',
                    address='Estate', city='Lahore', country='Pakistan', business_type='Manufacturer', categories='Boxes')

    with TestClient(app, cookies={'cp_session': 'admin'}) as client:
        for n in range(10):
            assert client.post(base, json=body(n), headers={'x-cardboard-client-ip': '198.51.100.1'}).status_code == 201
        assert client.post(base, json=body(50), headers={'x-cardboard-client-ip': '198.51.100.1'}).status_code == 429
        # a different visitor is not affected
        assert client.post(base, json=body(51), headers={'x-cardboard-client-ip': '198.51.100.2'}).status_code == 201


def test_complaint_on_sent_draft_blocks_next_draft(tmp_path):
    conn = sqlite3.connect(tmp_path / 'd.db')
    conn.row_factory = sqlite3.Row
    conn.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY);
        INSERT INTO users VALUES(1);
        CREATE TABLE stock_delivery_events(id TEXT PRIMARY KEY,provider_id TEXT NOT NULL,kind TEXT NOT NULL,created_at TEXT,payload_hash TEXT);""")
    conn.executescript(drafts.SCHEMA)
    conn.execute("INSERT INTO email_drafts VALUES(1,'outgoing','compose','me@example.test','S','B',NULL,'Draft',1,'t','t',NULL,NULL,NULL)")
    conn.execute("INSERT INTO email_draft_recipients VALUES(1,'to','Buyer@Example.test',NULL)")
    conn.execute("INSERT INTO email_approvals VALUES(1,1,1,'h','{}','Provider Accepted',1,'t',NULL,NULL,NULL)")
    conn.execute("INSERT INTO email_send_attempts VALUES(1,'key',1,'t','t','prov-1',NULL)")
    assert drafts.suppression_reason(conn, 'buyer@example.test') is None
    conn.execute("INSERT INTO stock_delivery_events VALUES('e1','prov-1','email.complained','t','x')")
    assert 'complaint' in drafts.suppression_reason(conn, 'buyer@example.test')
    assert drafts.suppression_reason(conn, 'other@example.test') is None


def test_onboarding_visitor_limit_is_off_without_trusted_address(tmp_path, monkeypatch):
    # 2026-12-01 review: without a trusted visitor address every request looks like the Next server,
    # so the per-visitor limit would become one limit for the whole site. It must be skipped instead.
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.delenv('CARDBOARD_TRUST_CLIENT_IP_HEADER', raising=False)
    path = storage.database_path()
    with closing(sqlite3.connect(path)) as conn, conn:
        _users(conn)
        conn.execute('CREATE TABLE enquiries(id TEXT PRIMARY KEY)')
        conn.execute("INSERT INTO sessions VALUES(?,1,'2099-01-01')", (session_hash('admin'),))
    onboarding.migrate(path)
    app = FastAPI()
    app.include_router(onboarding.router)
    base = '/api/v1/supplier-onboarding/applications'
    with TestClient(app, cookies={'cp_session': 'admin'}) as client:
        for n in range(12):
            body = dict(company=f'Company {n}', representative='Op', email=f'u{n}@example.test', phone=f'0300123{n:04d}',
                        address='Estate', city='Lahore', country='Pakistan', business_type='Manufacturer', categories='Boxes')
            assert client.post(base, json=body, headers={'x-cardboard-client-ip': '198.51.100.9'}).status_code == 201
