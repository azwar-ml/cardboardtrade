import sqlite3
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agents.buyer_rfq import price_evidence, storage
from core.auth import session_hash
from core.db import connection


def setup_price_case(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    with connection() as conn:
        conn.executescript("""
          CREATE TABLE buyers(id INTEGER PRIMARY KEY,name TEXT,country TEXT);
          CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,email TEXT,role TEXT,active INTEGER);
          CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT);
          INSERT INTO buyers VALUES(1,'Buyer Ltd','GB');
          INSERT INTO users VALUES(1,'Admin','admin@example.test','admin',1),
              (2,'Sales','sales@example.test','sales',1),(3,'Manager','manager@example.test','supplier_manager',1),
              (4,'Finance','finance@example.test','finance',1);
        """)
        for uid, token in ((1,'admin-token'),(2,'sales-token'),(3,'manager-token'),(4,'finance-token')):
            conn.execute('INSERT INTO sessions VALUES(?,?,?)',(session_hash(token),uid,'2099-01-01T00:00:00.000Z'))
    storage.migrate(connection)
    with connection() as conn:
        conn.execute("INSERT INTO buyer_rfqs(id,source_type,source_id,buyer_company,buyer_email,country,content_hash,created_at,updated_at) VALUES('RFQ-PRICE000000001','enquiry','ENQ-1','Buyer Ltd','buyer@example.test','GB','fixture','2026-12-08','2026-12-08')")
        conn.execute("INSERT INTO buyer_rfq_workflow(rfq_id,state,buyer_id,version) VALUES('RFQ-PRICE000000001','Received',1,0)")
        conn.execute("INSERT INTO buyer_portal_accounts(id,email,company,country,password_hash,created_at) VALUES(1,'buyer@example.test','Buyer Ltd','GB','unused','2026-12-08')")
        conn.execute("INSERT INTO buyer_portal_requests(rfq_id,account_id,request_key,payload) VALUES('RFQ-PRICE000000001',1,'setup','{}')")
        conn.execute("INSERT INTO buyer_portal_request_staff VALUES('RFQ-PRICE000000001',2)")
        conn.execute("INSERT INTO buyer_portal_documents(id,rfq_id,name,sender,content,created_at) VALUES('DOC-QUOTE','RFQ-PRICE000000001','buyer-quote.pdf','buyer',x'25504446','2026-12-08')")
        conn.execute("INSERT INTO buyer_portal_document_reviews(document_id,staff_id,decision,note,created_at) VALUES('DOC-QUOTE',1,'approved','Quote reviewed','2026-12-08')")
    app=FastAPI();app.include_router(price_evidence.router)
    return app


def quote_payload(**extra):
    return {'source_kind':'buyer_quote','product_description':'Corrugated shipping carton','specification':'5 ply, 400 x 300 x 250 mm','quantity':'1000','quantity_unit':'pieces','total_price':'850.00','currency':'GBP','delivery_basis':'DDP','shipping_included':True,'tax_included':False,'observed_on':'2026-12-01','source_label':'Buyer provided supplier quotation','document_id':'DOC-QUOTE',**extra}


def test_price_evidence_requires_role_assignment_and_independent_review(tmp_path, monkeypatch):
    app=setup_price_case(tmp_path,monkeypatch)
    sales=TestClient(app,cookies={'cp_session':'sales-token'})
    manager=TestClient(app,cookies={'cp_session':'manager-token'})
    admin=TestClient(app,cookies={'cp_session':'admin-token'})
    finance=TestClient(app,cookies={'cp_session':'finance-token'})
    path='/api/v1/buyer-rfq/deal-threads/RFQ-PRICE000000001/price-evidence'
    assert manager.get(path).status_code==403
    assert finance.get(path).status_code==403
    assert sales.get(path).json()['approved_buyer_documents'][0]['id']=='DOC-QUOTE'
    created=sales.post(path,headers={'Idempotency-Key':'buyer-price-test-0001'},json=quote_payload())
    assert created.status_code==201,created.text
    row=created.json(); assert row['status']=='pending_review'
    replay=sales.post(path,headers={'Idempotency-Key':'buyer-price-test-0001'},json=quote_payload())
    assert replay.status_code==200 and replay.json()['id']==row['id']
    conflict=sales.post(path,headers={'Idempotency-Key':'buyer-price-test-0001'},json=quote_payload(total_price='851.00'))
    assert conflict.status_code==409
    assert sales.post(path+f"/{row['id']}/review",json={'action':'approve','expected_version':0,'note':'Checked original'}).status_code==403
    reviewed=admin.post(path+f"/{row['id']}/review",json={'action':'approve','expected_version':0,'note':'Checked original'})
    assert reviewed.status_code==200 and reviewed.json()['status']=='approved'
    assert admin.get(path).json()['items'][0]['review_decision']=='approved'
    with connection() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute('UPDATE buyer_price_evidence SET price_minor=1 WHERE id=?',(row['id'],))
    assert TestClient(app).get(path).status_code==401


def test_price_evidence_rejects_restricted_or_unverified_public_sources(tmp_path, monkeypatch):
    app=setup_price_case(tmp_path,monkeypatch)
    sales=TestClient(app,cookies={'cp_session':'sales-token'})
    path='/api/v1/buyer-rfq/deal-threads/RFQ-PRICE000000001/price-evidence'
    for url in ('https://www.google.com/maps/place/example','https://www.yelp.com/biz/example'):
        payload=quote_payload(source_kind='public_listing',document_id=None,source_url=url,source_terms_confirmed=True)
        response=sales.post(path,headers={'Idempotency-Key':'public-'+str(len(url))},json=payload)
        assert response.status_code==422
    payload=quote_payload(source_kind='public_listing',document_id=None,source_url='https://buyer.example/product',source_terms_confirmed=False)
    assert sales.post(path,headers={'Idempotency-Key':'public-unconfirmed'},json=payload).status_code==422


def test_buyer_invoice_requires_approved_buyer_document(tmp_path, monkeypatch):
    app=setup_price_case(tmp_path,monkeypatch)
    sales=TestClient(app,cookies={'cp_session':'sales-token'})
    path='/api/v1/buyer-rfq/deal-threads/RFQ-PRICE000000001/price-evidence'
    payload=quote_payload(source_kind='buyer_invoice')
    assert sales.post(path,headers={'Idempotency-Key':'invoice-test-1'},json=payload).status_code==201
