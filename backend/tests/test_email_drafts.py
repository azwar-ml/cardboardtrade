import sqlite3
import base64

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from agents.supplier_stock_monitor import drafts


def test_draft_lifecycle(tmp_path, monkeypatch):
    database = tmp_path / 'drafts.db'

    def connect():
        conn = sqlite3.connect(database)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    with connect() as conn:
        conn.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY);
            INSERT INTO users VALUES(1);
            CREATE TABLE stock_messages(id INTEGER PRIMARY KEY,status TEXT);
            CREATE TABLE stock_delivery_events(id TEXT PRIMARY KEY,provider_id TEXT,kind TEXT,created_at TEXT,payload_hash TEXT);
            INSERT INTO stock_messages VALUES(1,'Quarantined');""")
    monkeypatch.setattr(drafts, 'connection', connect)
    monkeypatch.setattr(drafts, 'config', lambda: {'from': 'test@example.com'})
    drafts.migrate()
    drafts.migrate()
    app = FastAPI()
    app.include_router(drafts.router)
    route = '/api/v1/stock/drafts'
    client = TestClient(app)
    assert client.get(route).status_code == 401
    app.dependency_overrides[drafts.admin] = lambda: {'id': 1}
    payload = {'sender': 'test@example.com', 'subject': 'Original', 'recipients': [
        {'recipient_type': kind, 'email_address': kind + '@example.com'} for kind in ('to', 'cc', 'bcc')]}
    assert client.post(route, json={**payload, 'sender': 'other@example.com'}).status_code == 422
    assert client.post(route, json={**payload, 'recipients': [{'recipient_type': 'to', 'email_address': 'bad'}]}).status_code == 422
    response = client.post(route, json=payload)
    assert response.status_code == 201
    record = response.json()
    assert {r['recipient_type'] for r in record['recipients']} == {'to', 'cc', 'bcc'}
    listed = client.get(route).json()['rows'][0]
    assert listed['id'] == record['id']
    assert listed['sender'] == 'test@example.com'
    assert listed['recipient_summary'] == 'bcc@example.com, cc@example.com, to@example.com'
    assert listed['attachment_count'] == 0 and listed['approval_status'] == 'Not requested'
    path = f"{route}/{record['id']}"
    assert client.get(path).json() == record
    with connect() as conn:
        conn.execute("""INSERT INTO email_draft_attachments
            VALUES(1,?,'document.pdf','application/pdf',123,?,'internal-reference','2026-01-01T00:00:00Z')""",
            (record['id'], 'a' * 64))
    metadata = client.get(path).json()['attachments'][0]
    assert metadata['filename'] == 'document.pdf' and metadata['size'] == 123
    assert 'storage_reference' not in metadata
    assert client.post(path+'/approvals',json={'action':'request','revision':1}).status_code == 422
    edited = {**payload, 'subject': 'Edited', 'revision': 1}
    assert client.post(path, json=edited).json()['revision'] == 2
    assert client.post(path, json=edited).status_code == 409
    restarted = FastAPI()
    restarted.include_router(drafts.router)
    restarted.dependency_overrides[drafts.admin] = app.dependency_overrides[drafts.admin]
    client = TestClient(restarted)
    assert client.get(path).json()['subject'] == 'Edited'
    assert client.post(path + '/discard', json={'revision': 2}).json()['status'] == 'Discarded'
    history = client.get(path + '/revisions').json()
    assert [row['action'] for row in history] == ['Discarded', 'Edited', 'Created']
    assert history[-1]['snapshot']['subject'] == 'Original'
    with connect() as conn:
        assert conn.execute('SELECT status FROM stock_messages WHERE id=1').fetchone()[0] == 'Quarantined'

    monkeypatch.setattr(drafts, 'config', lambda: {'from':'test@example.com','live_ready':True})
    submissions = []

    def submit(_self, message, key, confirmation):
        submissions.append((message, key, confirmation))
        assert client.post(approval_path, json=send).json()['status'] == 'Sending'
        return {'id':'qa-provider-id'}

    monkeypatch.setattr(drafts.ResendOutbound, 'submit', submit)
    record = client.post(route, json={**payload,'body_text':'Test body'}).json()
    file_path = f"{route}/{record['id']}/attachments"
    assert client.post(file_path+'?revision=1',files={'files':('../bad.pdf',b'%PDF-1.4')}).status_code == 422
    assert client.post(file_path+'?revision=1',files={'files':('bad.pdf',b'plain text')}).status_code == 422
    data = b'Attachment test'
    upload = client.post(file_path+'?revision=1',files={'files':('hello.txt',data)})
    assert upload.status_code == 200
    attachment = upload.json()['attachments'][0]
    duplicate = client.post(f"{route}/{record['id']}/duplicate", json={'revision':2})
    assert duplicate.status_code == 201
    duplicate_record = duplicate.json()
    assert duplicate_record['id'] != record['id']
    assert duplicate_record['revision'] == 1
    assert duplicate_record['attachments'][0]['content_hash'] == attachment['content_hash']
    duplicate_download = f"{route}/{duplicate_record['id']}/attachments/{duplicate_record['attachments'][0]['id']}"
    assert client.get(duplicate_download).content == data
    assert client.post(f"{route}/{record['id']}/duplicate", json={'revision':1}).status_code == 409
    download = f"{file_path}/{attachment['id']}"
    assert client.get(download).content == data
    assert client.get(f"{route}/{record['id']+1}/attachments/{attachment['id']}").status_code == 404
    assert client.post(file_path+'?revision=1',files={'files':('hello.txt',data)}).status_code == 409
    approval_path = f"{route}/{record['id']}/approvals"
    assert TestClient(app).post(approval_path,json={'action':'request','revision':2}).status_code == 200
    pending = client.post(approval_path,json={'action':'request','revision':2}).json()
    assert client.get(route+'/outbox/list',params={'status':'Pending Approval'}).json()['rows'][0]['id'] == pending['id']
    decision = {'revision':2,'approval_id':pending['id']}
    assert client.post(approval_path,json={**decision,'action':'reject','reason':'QA'}).json()['status']=='Rejected'
    pending = client.post(approval_path,json={'action':'request','revision':2}).json()
    decision['approval_id'] = pending['id']
    assert client.post(approval_path,json={**decision,'action':'approve'}).json()['status']=='Approved'
    send = {**decision,'action':'send','confirmation':'SEND LIVE'}
    with connect() as conn:
        conn.execute('UPDATE email_draft_attachment_bytes SET content=?',(b'Corrupted bytes',))
    assert client.get(download).status_code == 409
    assert client.post(approval_path,json=send).status_code == 409
    assert not submissions
    with connect() as conn:
        conn.execute('UPDATE email_draft_attachment_bytes SET content=?',(data,))
    assert client.post(approval_path,json=send).json()['status']=='Provider Accepted'
    assert client.post(approval_path,json=send).json()['provider_id']=='qa-provider-id'
    assert len(submissions)==1 and submissions[0][0]['bcc']==['bcc@example.com']
    assert submissions[0][0]['attachments'] == [
        {'filename':'hello.txt','content_type':'text/plain','content':base64.b64encode(data).decode('ascii')}]
    assert client.get(route+'/outbox/list',params={'status':'Provider Accepted'}).json()['rows'][0]['provider_id']=='qa-provider-id'
    assert client.get(route+'/outbox/list',params={'status':'Failed'}).json()['rows']==[]

    extra = client.post(route,json={**payload,'body_text':'Another message'}).json()
    extra_path = f"{route}/{extra['id']}"
    request = {'action':'request','revision':1}
    pending = client.post(extra_path+'/approvals',json=request).json()
    approve = {'action':'approve','revision':1,'approval_id':pending['id']}
    assert client.post(extra_path+'/approvals',json=approve).json()['status']=='Approved'
    assert client.post(extra_path,json={**payload,'revision':1,'body_text':'Edited message'}).json()['revision']==2
    assert client.get(extra_path+'/approvals').json()[0]['status']=='Approval Invalidated'
    assert client.post(extra_path+'/approvals',json={**approve,'action':'send','confirmation':'SEND LIVE'}).status_code==409
    for definite, expected in ((False,'Submission Outcome Unknown'),(True,'Failed')):
        message = client.post(route,json={**payload,'body_text':'Failure fixture'}).json()
        endpoint = f"{route}/{message['id']}/approvals"
        pending = client.post(endpoint,json=request).json()
        approve = {'action':'approve','revision':1,'approval_id':pending['id']}
        assert client.post(endpoint,json=approve).status_code==200

        def fail(*_args):
            from agents.supplier_stock_monitor.mail import ProviderError
            error = ProviderError('Mock provider rejection' if definite else 'Mock provider timeout')
            error.definite_rejection = definite
            raise error

        monkeypatch.setattr(drafts.ResendOutbound,'submit',fail)
        assert client.post(endpoint,json={**approve,'action':'send','confirmation':'SEND LIVE'}).json()['status']==expected
