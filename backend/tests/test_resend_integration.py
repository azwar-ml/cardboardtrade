"""Resend contracts and complete inbound processing, with zero live providers."""
import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import Mock
import httpx
import pytest
from openpyxl import Workbook
from fastapi.testclient import TestClient
from test_discovery import database
from test_stock_monitor import stock, client, request, outgoing, approve_send, run
from agents.supplier_stock_monitor import mail, storage, communications, attachments, domain, workflow
from main import app
from agents.supplier_stock_monitor import drafts

HTTP_CLIENT=httpx.Client


def test_signed_delivery_evidence_for_standalone_draft(stock,monkeypatch):
    inbound_enabled(monkeypatch)
    drafts.migrate()
    with storage.connection() as conn:
        draft_id=conn.execute("""INSERT INTO email_drafts(sender,subject,body_text,revision,created_at,updated_at)
            VALUES('stock@test.invalid','Fixture','Fixture',1,?,?)""",(storage.now(),storage.now())).lastrowid
        approval_id=conn.execute("""INSERT INTO email_approvals
            (draft_id,revision,content_hash,snapshot,status,requested_by,requested_at)
            VALUES(?,1,'fixture','{}','Provider Accepted',1,?)""",(draft_id,storage.now())).lastrowid
        conn.execute("""INSERT INTO email_send_attempts(approval_id,idempotency_key,actor,submitted_at,provider_id)
            VALUES(?,'fixture-delivery',1,?,'qa-draft-delivery')""",(approval_id,storage.now()))
    path='/api/v1/stock/drafts/outbox/list'
    assert client().get(path).json()['rows'][0]['delivery'] is None
    for event_id, kind in [('qa-delivered','email.delivered'),('qa-delay','email.delivery_delayed')]:
        raw,headers=signed({'type':kind,'data':{'email_id':'qa-draft-delivery'}},event_id)
        assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).status_code==200
        assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).json()['duplicate']
    row=client().get(path).json()['rows'][0]
    assert row['status']=='Provider Accepted'
    assert row['delivery']['status']=='Delivered' and row['delivery']['id']=='qa-delivered'
    counts=client().get('/api/v1/stock/email-overview').json()['counts']
    assert counts['outgoing_emails']==counts['delivered']==1
SECRET=base64.b64encode(b'qa-resend-signature-secret').decode()
CSV=b'SKU,Product name,Category,Quantity,Stock unit,Unit price,Currency,Pricing unit,MOQ,Lead days\nSKU1,Board,Shipping Box,20,ton,60,PKR,ton,10,7\n'


def signed(payload,event_id='qa-event'):
    raw=payload if isinstance(payload,bytes) else json.dumps(payload).encode()
    stamp=str(int(time.time()))
    signature=base64.b64encode(hmac.new(base64.b64decode(SECRET),event_id.encode()+b'.'+stamp.encode()+b'.'+raw,hashlib.sha256).digest()).decode()
    return raw,{'svix-id':event_id,'svix-timestamp':stamp,'svix-signature':'v1,'+signature,'content-type':'application/json'}


def inbound_enabled(monkeypatch):
    monkeypatch.setenv('STOCK_WEBHOOK_SECRET','whsec_'+SECRET)
    monkeypatch.setenv('STOCK_INBOUND_AUTHORIZED','true')
    monkeypatch.setenv('RESEND_API_KEY','re_QA_MOCK_NOT_A_REAL_KEY')
    monkeypatch.setattr(mail, 'resend_key', lambda: os.environ.get('RESEND_API_KEY', ''))


def transport(monkeypatch,handler):
    original=HTTP_CLIENT
    # Contract tests use synthetic keys and an in-memory transport, even when
    # the global provider kill switch is enabled for the rest of the QA run.
    monkeypatch.setattr(mail, 'resend_key', lambda: os.environ.get('RESEND_API_KEY', ''))
    calls=[]
    def capture(request):
        calls.append(request)
        return handler(request)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(capture),**kwargs))
    return calls


def incoming_data(thread,body='Current stock list',**changes):
    return {'id':'qa-email-1','from':'supplier@fixture.invalid','to':['stock@cardboardpackage.com'],
            'subject':'Updated availability','text':body,'html':None,'created_at':storage.now(),
            'headers':{'x-cardboard-thread':thread},'authentication':{'spf':'pass','dkim':'pass','dmarc':'pass'},**changes}


def provider(monkeypatch,data,content=CSV,name='stock.csv',metadata_change=None):
    def handler(req):
        if req.url.host=='api.resend.com' and req.url.path.endswith('/attachments'):
            item={'id':'qa-file','filename':name,'size':len(content),'download_url':'https://inbound-cdn.resend.com/qa-file?signature=not-secret',
                  'expires_at':'2099-01-01T00:00:00Z','content_disposition':'attachment',**(metadata_change or {})}
            return httpx.Response(200,json={'data':[item],'has_more':False})
        if req.url.host=='api.resend.com':return httpx.Response(200,json=data)
        assert req.url.host=='inbound-cdn.resend.com'
        assert 'authorization' not in req.headers
        return httpx.Response(200,content=content)
    return transport(monkeypatch,handler)


def receive(monkeypatch,body='Current stock list',content=CSV,name='stock.csv',metadata_change=None):
    inbound_enabled(monkeypatch);r=request()
    with storage.connection() as conn:thread=storage.required(conn,'stock_requests',r['id'])['thread_token']
    calls=provider(monkeypatch,incoming_data(thread,body),content,name,metadata_change)
    raw,headers=signed({'type':'email.received','data':{'email_id':'qa-email-1'}})
    response=TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers)
    return response,calls,(raw,headers),r


def test_config_keeps_secrets_private_and_modes_separate(stock,monkeypatch):
    inbound_enabled(monkeypatch)
    config=mail.config()
    assert config['key_configured'] and config['webhook_configured']
    assert config['from']=='stock@cardboardpackage.com'
    assert config['proposed_reply_to']=='stock@inbound.cardboardpackage.com'
    assert not config['live_ready'] and config['mode']=='mock'
    assert 're_QA_MOCK_NOT_A_REAL_KEY' not in json.dumps(config)


def test_outbound_idempotency_is_stable_and_conversation_scoped(stock,monkeypatch):
    for key,value in {'STOCK_EMAIL_MODE':'resend','STOCK_ENVIRONMENT':'production','STOCK_RESEND_DOMAIN_VERIFIED':'true',
                      'STOCK_LIVE_SEND_AUTHORIZATION':'authorized','RESEND_API_KEY':'re_QA_MOCK'}.items():monkeypatch.setenv(key,value)
    calls=transport(monkeypatch,lambda req:httpx.Response(200,json={'id':'qa-provider'}))
    message={'id':1,'recipient':'supplier@fixture.invalid','subject':'Stock request','body':'Confirm current availability.'}
    for token in ('thread-one','thread-one','thread-two'):mail.ResendOutbound().send(message,token,'SEND LIVE')
    keys=[c.headers['idempotency-key'] for c in calls]
    assert keys[0]==keys[1] and keys[0]!=keys[2]
    payload=json.loads(calls[0].content)
    assert payload['from']=='stock@cardboardpackage.com' and payload['to']==['supplier@fixture.invalid']
    assert payload['reply_to']=='stock@cardboardpackage.com' and payload['headers']['X-Cardboard-Thread']=='thread-one'


@pytest.mark.parametrize('code',[400,401,403,429,500,503])
def test_dispatch_records_exact_safe_provider_error_and_never_resends(stock,monkeypatch,code):
    r=request();m=outgoing(r['id'])
    assert client().post(f"/api/v1/stock/messages/{m['id']}/review",json={'action':'approve','version':m['version'],'note':'QA review'}).status_code==200
    for key,value in {'STOCK_EMAIL_MODE':'resend','STOCK_ENVIRONMENT':'production','STOCK_RESEND_DOMAIN_VERIFIED':'true',
                      'STOCK_LIVE_SEND_AUTHORIZATION':'authorized','RESEND_API_KEY':'re_QA_SECRET_MUST_NOT_LEAK'}.items():monkeypatch.setenv(key,value)
    calls=transport(monkeypatch,lambda req:httpx.Response(code,text='re_QA_SECRET_MUST_NOT_LEAK'))
    with storage.connection() as conn:m=storage.required(conn,'stock_messages',m['id'])
    with pytest.raises(ValueError,match='Resend HTTP '+str(code)):communications.dispatch(m['id'],1,m['version'],'SEND LIVE')
    with pytest.raises(ValueError):communications.dispatch(m['id'],1,m['version'],'SEND LIVE')
    with storage.connection() as conn:
        stored=storage.required(conn,'stock_messages',m['id']);assert stored['status']=='Dispatch Uncertain'
        assert 'Resend HTTP '+str(code) in stored['error'] and 'SECRET' not in stored['error']
    assert len(calls)==1


def test_delivery_events_work_without_inbound_dns_and_failures_stop_followups(stock,monkeypatch):
    r=request();approve_send(r)
    monkeypatch.setenv('STOCK_WEBHOOK_SECRET','whsec_'+SECRET);monkeypatch.setenv('STOCK_INBOUND_AUTHORIZED','false')
    for kind,event in [('email.failed','qa-failed'),('email.delivered','qa-stale-delivered')]:
        raw,headers=signed({'type':kind,'data':{'email_id':'mock-stock-1'}},event)
        assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).status_code==200
        assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).json()['duplicate']
    with storage.connection() as conn:
        assert storage.required(conn,'stock_messages',1)['status']=='Delivery Failed'
        assert storage.required(conn,'stock_requests',r['id'])['next_followup_at'] is None
    raw,headers=signed({'type':'email.received','data':{'email_id':'qa-email'}})
    assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).status_code==503


@pytest.mark.parametrize('payload',[b'invalid',b'[]',b'{}',b'{"type":"email.received","data":null}',b'{"type":"email.received","data":{"email_id":"../private"}}'])
def test_malformed_signed_event_is_rejected_without_record_changes(stock,monkeypatch,payload):
    inbound_enabled(monkeypatch);raw,headers=signed(payload)
    assert TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers).status_code==400
    with storage.connection() as conn:assert not conn.execute('SELECT 1 FROM stock_delivery_events').fetchone()


@pytest.mark.parametrize('authentication,expected',[({'dmarc':'pass','dkim':'pass'},True),({'dmarc':'fail','dkim':'pass'},False),({},False),('pass',False)])
def test_provider_authentication_cannot_be_overridden_by_forged_headers(stock,monkeypatch,authentication,expected):
    inbound_enabled(monkeypatch);monkeypatch.setenv('STOCK_TRUSTED_AUTHSERV_ID','trusted.receiver')
    headers={'authentication-results':'trusted.receiver; dmarc=pass header.from=fixture.invalid'}
    assert mail.authenticated_sender(headers,'supplier@fixture.invalid',authentication)==expected


def test_html_only_content_and_matching_recipient_are_normalized(stock,monkeypatch):
    inbound_enabled(monkeypatch);monkeypatch.setenv('STOCK_REPLY_TO','stock@inbound.cardboardpackage.com')
    data=incoming_data('token',None,to=['other@fixture.invalid','stock@inbound.cardboardpackage.com'],html='<p>Current stock</p>')
    transport(monkeypatch,lambda req:httpx.Response(200,json=data))
    result=mail.ResendInbound().receive({'data':{'email_id':'qa-email-1'}})
    assert result['body']=='' and result['recipient']=='stock@inbound.cardboardpackage.com' and result['authenticated']


def test_signed_csv_reply_retains_attachments_and_admin_updates_only_selected_fields(stock,monkeypatch):
    response,calls,event,r=receive(monkeypatch)
    assert response.status_code==200,response.text
    result=response.json();assert result['attachments']['status']=='Stored';mid=result['id']
    assert TestClient(app).post('/api/v1/stock-hooks/resend',content=event[0],headers=event[1]).json()['duplicate']
    assert len(calls)==3
    with storage.connection() as conn:
        attachment=conn.execute('SELECT * FROM stock_attachments').fetchone();assert attachment['sha256']==hashlib.sha256(CSV).hexdigest()
        assert domain.inventory(conn,1)['data']['quantity'] is None
    assert client().get('/api/v1/stock/attachments/'+str(attachment['id'])).content==CSV
    p=run(mid)[0];assert not p['errors'],p
    assert p['proposed']['quantity']=='20' and p['proposed']['quantity_unit']=='ton'
    assert p['proposed']['moq']==10 and p['proposed']['lead_days']==7
    assert client().post(f"/api/v1/stock/proposals/{p['id']}/review",json={'action':'approve','version':p['version'],
        'fields':['quantity','quantity_unit','availability'],'note':'QA confirms quantity only'}).status_code==200
    with storage.connection() as conn:
        current=domain.inventory(conn,1);assert current['data']['quantity']=='20' and current['data']['price']=='50'
        assert conn.execute('SELECT count(*) FROM stock_events').fetchone()[0]==1
        assert not conn.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('metadata',[{'download_url':'http://127.0.0.1/private'}, {'download_url':'https://api.resend.com/private'},
    {'download_url':'https://inbound-cdn.resend.com:444/private'},{'size':100000000},{'expires_at':'2020-01-01T00:00:00Z'}])
def test_bad_download_metadata_keeps_reply_but_blocks_processing(stock,monkeypatch,metadata):
    response,calls,event,r=receive(monkeypatch,metadata_change=metadata)
    assert response.status_code==200;result=response.json();assert result['attachments']['status']=='Failed'
    assert len(calls)==2
    assert client().post(f"/api/v1/stock/messages/{result['id']}/process",json={}).status_code==409
    with storage.connection() as conn:
        assert storage.required(conn,'stock_messages',result['id'])['body']=='Current stock list'
        assert not conn.execute('SELECT 1 FROM stock_attachments').fetchone()
        assert not conn.execute('SELECT 1 FROM stock_events').fetchone()


def test_explicit_attachment_retry_is_idempotent_and_clears_blocker(stock,monkeypatch):
    response,calls,event,r=receive(monkeypatch,metadata_change={'size':100000000});mid=response.json()['id']
    inbound_enabled(monkeypatch)
    with storage.connection() as conn:thread=storage.required(conn,'stock_requests',r['id'])['thread_token']
    calls=provider(monkeypatch,incoming_data(thread))
    for _ in range(2):assert client().post(f'/api/v1/stock/messages/{mid}/attachments/retrieve',json={}).json()['status']=='Stored'
    with storage.connection() as conn:
        assert conn.execute('SELECT count(*) FROM stock_attachments').fetchone()[0]==1
        assert storage.required(conn,'stock_messages',mid)['error'] is None


def test_unknown_sender_is_quarantined_without_downloading_attachments(stock,monkeypatch):
    inbound_enabled(monkeypatch);r=request()
    with storage.connection() as conn:thread=storage.required(conn,'stock_requests',r['id'])['thread_token']
    calls=provider(monkeypatch,incoming_data(thread,**{'from':'unknown@fixture.invalid'}))
    raw,headers=signed({'type':'email.received','data':{'email_id':'qa-email-1'}})
    response=TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers)
    assert response.json()['status']=='Quarantined' and len(calls)==1
    assert TestClient(app).get('/api/v1/stock/email-overview').status_code == 401
    overview = client().get('/api/v1/stock/email-overview')
    assert overview.status_code == 200
    data = overview.json()
    assert data['counts']['incoming_emails'] == data['counts']['quarantined'] == 1
    row = data['rows'][0]
    assert row['id'] == response.json()['id']
    assert row['quarantine_reason'] == 'Ambiguous thread, unauthenticated or unknown sender'
    assert 'body' not in row and 'html' not in row


def pdf(lines):
    text='BT /F1 10 Tf 30 750 Td '+''.join('('+line+') Tj 0 -15 Td ' for line in lines)+'ET'
    objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',f'<< /Length {len(text)} >>\nstream\n{text}\nendstream']
    data=b'%PDF-1.4\n';offsets=[0]
    for i,obj in enumerate(objects,1):offsets.append(len(data));data+=f'{i} 0 obj\n{obj}\nendobj\n'.encode()
    start=len(data);data+=b'xref\n0 6\n0000000000 65535 f \n'
    data+=b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    return data+f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF'.encode()


@pytest.mark.parametrize('kind',['pdf','xlsx'])
def test_provider_document_formats_use_existing_evidence_pipeline(stock,monkeypatch,kind):
    if kind=='pdf':content=pdf(['SKU: SKU1','We currently have 20 tons of 300 GSM board.','Price will be confirmed tomorrow.'])
    else:
        workbook=Workbook();sheet=workbook.active
        for row in [line.split(',') for line in CSV.decode().strip().splitlines()]:sheet.append(row)
        buffer=io.BytesIO();workbook.save(buffer);content=buffer.getvalue()
    response,calls,event,r=receive(monkeypatch,content=content,name='stock.'+kind)
    assert response.json()['attachments']['status']=='Stored'
    proposals=run(response.json()['id']);assert proposals and proposals[0]['proposed']['quantity']=='20'
    assert any('Attachment' in evidence['location'] for evidence in proposals[0]['evidence'].values())


def test_attachment_reservation_blocks_queue_races_and_recovers_after_restart(stock,monkeypatch):
    attempts=[]
    def fetch(self,identifier,limit):
        with storage.connection() as conn:mid=conn.execute("SELECT id FROM stock_messages WHERE direction='incoming' ORDER BY id DESC LIMIT 1").fetchone()[0]
        attempts.append(client().post(f'/api/v1/stock/messages/{mid}/process',json={}).status_code)
        assert client().post(f'/api/v1/stock/messages/{mid}/attachments/retrieve',json={}).status_code==409
        return [{'name':'stock.csv','data':CSV,'provider_attachment_id':'qa-file'}]
    monkeypatch.setattr(mail.ResendInbound,'attachments',fetch)
    response,calls,event,r=receive(monkeypatch);assert response.json()['attachments']['status']=='Stored'
    mid=response.json()['id']
    with storage.connection() as conn:
        conn.execute("UPDATE stock_jobs SET stage='Fetching provider attachments',updated_at=? WHERE message_id=?",(storage.now(),mid))
        conn.execute('UPDATE stock_messages SET error=? WHERE id=?',(attachments.FAILURE_PREFIX+'interrupted',mid))
    assert client().post(f'/api/v1/stock/messages/{mid}/attachments/retrieve',json={}).status_code==409
    workflow.recover()
    assert client().post(f'/api/v1/stock/messages/{mid}/attachments/retrieve',json={}).json()['status']=='Stored'
    assert attempts==[409,409]
    with storage.connection() as conn:assert conn.execute('SELECT count(*) FROM stock_attachments').fetchone()[0]==1


@pytest.mark.parametrize('problem',['redirect','oversize','mismatch','unsupported'])
def test_download_failures_are_bounded_and_do_not_queue_partial_evidence(stock,monkeypatch,problem):
    inbound_enabled(monkeypatch);r=request()
    with storage.connection() as conn:
        thread=storage.required(conn,'stock_requests',r['id'])['thread_token']
        config=json.loads(conn.execute('SELECT payload FROM stock_settings').fetchone()[0]);config['attachment_mb']=1
        conn.execute('UPDATE stock_settings SET payload=?',(json.dumps(config),))
    def handler(req):
        if req.url.host=='api.resend.com':
            if req.url.path.endswith('/attachments'):
                return httpx.Response(200,json={'data':[{'filename':'stock.exe' if problem=='unsupported' else 'stock.csv',
                    'size':1,'download_url':'https://inbound-cdn.resend.com/fixture','expires_at':'2099-01-01T00:00:00Z'}]})
            return httpx.Response(200,json=incoming_data(thread))
        assert req.url.host=='inbound-cdn.resend.com' and 'authorization' not in req.headers
        if problem=='redirect':return httpx.Response(302,headers={'Location':'http://127.0.0.1/private'})
        return httpx.Response(200,content=b'A'*(1024*1024+1) if problem=='oversize' else CSV)
    calls=transport(monkeypatch,handler);raw,headers=signed({'type':'email.received','data':{'email_id':'qa-email-1'}})
    response=TestClient(app).post('/api/v1/stock-hooks/resend',content=raw,headers=headers)
    assert response.status_code==200 and response.json()['attachments']['status']=='Failed'
    mid=response.json()['id'];assert client().post(f'/api/v1/stock/messages/{mid}/process',json={}).status_code==409
    assert len(calls)==(2 if problem=='unsupported' else 3)
    with storage.connection() as conn:
        assert not conn.execute('SELECT 1 FROM stock_attachments').fetchone()
        assert not conn.execute('SELECT 1 FROM stock_proposals').fetchone()
