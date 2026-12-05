from datetime import datetime, timezone
from decimal import Decimal
import asyncio
import base64
import hashlib
import hmac
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest import fixture, mark, raises
from fastapi import HTTPException

from agents.buyer_matching.api import router as matching_router
from agents.buyer_matching import service as matching_service
from agents.buyer_rfq.api import router as rfq_router
from agents.buyer_discovery.api import router as buyer_discovery_router
from agents.buyer_discovery.storage import save_lead as save_buyer_lead
from agents.operations import api, legacy, pricing
from agents.supplier_stock_monitor import drafts
from agents.supplier_stock_monitor import api as stock_api, communications, domain, mail, workflow as stock_workflow
from agents.supplier_stock_monitor.models import Enquiry
from agents.supplier_stock_monitor.workflow_console import router as intent_handoff_router
from agents.supplier_discovery.api import router as discovery_router
from agents.supplier_discovery.storage import connection, database_fingerprint, now, save_lead
from agents.supplier_qualification.api import router as qualification_router
from agents.supplier_qualification import workflow as qualification_workflow
from agents.supplier_qualification.models import Evidence
from agents.supplier_catalog_intake.api import router as catalog_router
from agents.supplier_catalog_intake import workflow as catalog_workflow
from test_buyer_matching import create_requirement, run_job, seed_offer, setup

ROOT = '/api/v1/operations'
POLICY = {'minimum_margin':'9','low_margin':'Needs Review','reason':'Approved financial fixture thresholds'}


def quote(**overrides):
    return {'catalog_id':1,'quantity':'100','unit':'pieces','selling_price':'55',
            'currency':'PKR','valid_until':'2099-01-01T00:00:00Z',
            'freight':{'amount':'100','evidence':'Controlled freight fixture'}, **overrides}


@fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    setup(tmp_path)
    api.migrate()
    drafts.migrate()
    app = FastAPI()
    app.include_router(api.router)
    app.include_router(legacy.router)
    app.include_router(matching_router)
    app.include_router(drafts.router)
    app.include_router(rfq_router)
    app.include_router(intent_handoff_router)
    for router in (buyer_discovery_router, discovery_router, qualification_router, catalog_router,
                   stock_api.router, stock_api.webhooks):
        app.include_router(router)
    return TestClient(app)


def run_supplier_chain(client, monkeypatch, vendor_id, trace, *, inventory_drill=False):
    company = f'Fixture Board Supplier {vendor_id}'
    supplier_email = f'team@vendor{vendor_id}.invalid'
    sku = f'BOX{vendor_id}'
    independent_url = f'https://registry.invalid/supplier/{vendor_id}'
    source_url = f'https://vendor{vendor_id}.invalid/'
    with connection() as conn:
        conn.execute("INSERT INTO vendors(id,code,name,status,email) VALUES(?,?,?,'active',?)",
                     (vendor_id, sku, company, supplier_email))
        lead, _ = save_lead(conn, {'company':company,'website':source_url,'city':'Lahore','country':'Pakistan','products':['Corrugated cartons']},
                            f'{trace}:supplier:{vendor_id}', 'Automated Discovery',
                            {'text_excerpt':company+' manufactures corrugated cartons in Lahore.'}, source_url)
    linked = client.post(f'/api/v1/discovery/leads/{lead}/review',
                         json={'action':'review','linked_vendor_id':vendor_id,'note':trace})
    assert linked.status_code == 200, linked.text

    async def independent_fixture(*_):
        return [Evidence(id=f'{trace}:identity:{vendor_id}', url=independent_url, kind='independent',
                         observed_at=now(), text=company+' is recorded as a carton manufacturer in Lahore.')], []

    monkeypatch.setattr(qualification_workflow.research, 'research', independent_fixture)
    job, _ = qualification_workflow.create_job('verification', {'research':True,'ai':False}, 'fixture', lead)
    asyncio.run(qualification_workflow.run_job(job))
    reviewed = client.post(f'/api/v1/qualification/jobs/{job}/review', json={'status':'Reviewed','note':trace})
    assert reviewed.status_code == 200, reviewed.text
    contents = ('SKU,Product name,Category,Material,Grade,GSM,Length,Width,Unit,Price,Currency,Pricing unit,MOQ,Lead days,Location,Price valid until\n'
                f'{sku},Corrugated cartons,Shipping Box,Corrugated board,A,300,100,200,mm,50,PKR,piece,100,2,Lahore,2099-01-01\n')
    imported = client.post('/api/v1/catalog/imports', data={'vendor_id':vendor_id},
                           files={'file':(f'{trace}-{sku}.csv',contents.encode())})
    assert imported.status_code == 200, imported.text
    import_id = imported.json()['id']
    asyncio.run(catalog_workflow.run_job(import_id))
    row = client.get('/api/v1/catalog/rows',params={'job':import_id}).json()['rows'][0]
    review_path = f'/api/v1/catalog/imports/{import_id}/review'
    for action in ('approve','publish'):
        if inventory_drill and action == 'publish':
            crashed = run_backend_process(
                "import os\nfrom agents.supplier_catalog_intake import workflow\n"
                "from agents.supplier_discovery.storage import connection\n"
                "with connection() as c:\n"
                " c.execute('BEGIN IMMEDIATE')\n"
                " c.create_function('fixture_exit',0,lambda:os._exit(81))\n"
                " c.execute('CREATE TEMP TRIGGER fixture_catalog AFTER INSERT ON catalog_products BEGIN SELECT fixture_exit(); END')\n"
                f" workflow.publish(c,{import_id!r},[{row['id']}],1)")
            assert crashed.returncode == 81, crashed.stderr
            with connection() as conn:
                check_sqlite(conn)
                assert conn.execute('SELECT count(*) FROM catalog_products').fetchone()[0] == 0
                assert conn.execute('SELECT status FROM catalog_rows WHERE id=?',(row['id'],)).fetchone()[0] == 'Approved'
        reviewed = client.post(review_path,json={'action':action,'ids':[row['id']],'note':trace})
        assert reviewed.status_code == 200, reviewed.text
    root = f'/api/v1/stock/suppliers/{vendor_id}'
    assert client.post(root+'/policy',json={'enabled':True,'note':trace}).status_code == 200
    assert client.post(root+'/contacts',json={'name':'Fixture contact','email':supplier_email,
                                             'confirmed':True,'reference':trace}).status_code == 200
    with connection() as conn:
        watch = conn.execute('SELECT id FROM stock_watch WHERE vendor_id=?',(vendor_id,)).fetchone()['id']
        contact = conn.execute('SELECT id FROM stock_contacts WHERE vendor_id=?',(vendor_id,)).fetchone()['id']
        assert domain.eligibility(conn,vendor_id,contact) == []
        request = communications.create_request(conn,Enquiry(vendor_id=vendor_id,contact_id=contact,watch_ids=[watch]),1)
        message = conn.execute("SELECT id,version FROM stock_messages WHERE request_id=? AND direction='outgoing'",
                               (request['id'],)).fetchone()
        thread = conn.execute('SELECT thread_token FROM stock_requests WHERE id=?',(request['id'],)).fetchone()[0]
    monkeypatch.setenv('STOCK_EMAIL_MODE','mock')
    approved = client.post(f"/api/v1/stock/messages/{message['id']}/review",
                           json={'action':'approve','version':message['version'],'note':trace})
    assert approved.status_code == 200, approved.text
    assert communications.dispatch(message['id'],1,message['version']+1)['status'] == 'Mock Sent'

    secret = b'controlled-joined-webhook'
    monkeypatch.setenv('STOCK_INBOUND_AUTHORIZED','true')
    monkeypatch.setenv('STOCK_WEBHOOK_SECRET',base64.b64encode(secret).decode())
    monkeypatch.setattr(mail.ResendInbound,'attachments',lambda *args:[])
    identifier = f'{trace}-{vendor_id}'
    monkeypatch.setattr(mail.ResendInbound,'receive',lambda *_: {
        'source_id':'resend:'+identifier,'sender':supplier_email,'thread_token':thread,
        'authenticated':True,'body':f'SKU: {sku}\nWe currently have 600 pieces.\nPrice: PKR 50 per piece\nValid until: 2099-01-01',
    })
    raw = json.dumps({'type':'email.received','data':{'email_id':identifier}}).encode()
    stamp = str(int(time.time()))
    signature = base64.b64encode(hmac.new(secret,f'{identifier}.{stamp}.'.encode()+raw,hashlib.sha256).digest()).decode()
    headers = {'svix-id':identifier,'svix-timestamp':stamp,'svix-signature':'v1,'+signature,'content-type':'application/json'}
    reply = client.post('/api/v1/stock-hooks/resend',content=raw,headers=headers)
    assert reply.status_code == 200 and reply.json()['status'] == 'Received', reply.text
    assert client.post('/api/v1/stock-hooks/resend',content=raw,headers=headers).json()['duplicate']
    processing = client.post(f"/api/v1/stock/messages/{reply.json()['id']}/process")
    assert processing.status_code == 200, processing.text
    asyncio.run(stock_workflow.run_job(processing.json()['job_id']))
    proposal = next(row for row in client.get('/api/v1/stock/proposals').json()['rows'] if row['message_id']==reply.json()['id'])
    if inventory_drill:
        return proposal
    decision = client.post(f"/api/v1/stock/proposals/{proposal['id']}/review",
                           json={'action':'approve','version':proposal['version'],'note':trace,
                                 'fields':['quantity','quantity_unit','availability','price','currency','price_unit']})
    assert decision.status_code == 200, decision.text
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        repeat = stock_workflow.approve_proposal(conn,proposal['id'],['quantity'],1,proposal['version'],trace)
        assert repeat['reused'] is True
        assert conn.execute('SELECT count(*) FROM stock_events WHERE proposal_id=?',(proposal['id'],)).fetchone()[0] == 1
    return {'supplier_lead':lead,'qualification':job,'catalog_job':import_id,'stock_event':identifier,
            'stock_proposal':proposal['id']}


def test_generic_commercial_drafts_cannot_enter_approval(client, monkeypatch):
    client.cookies.set('cp_session', 'match-admin')
    monkeypatch.setattr(drafts, 'config', lambda: {'from':'admin@example.invalid','live_ready':True})
    base = '/api/v1/stock/drafts'
    message = {'sender':'admin@example.invalid','subject':'Business update','body_text':'Please see the details.',
               'recipients':[{'recipient_type':'to','email_address':'buyer@example.invalid'}]}
    for details in ({'body_text':'1000 cartons at USD 1.25 each'},
                    {'related_business_entity':'shortlist:2'},
                    {'subject':'Commercial offer'}):
        item = client.post(base, json={**message, **details}).json()
        target = f"{base}/{item['id']}/approvals"
        assert client.post(target, json={'action':'request','revision':1}).status_code == 409
        assert client.get(target).json() == []
    item = client.post(base, json=message).json()
    target = f"{base}/{item['id']}"
    attachment = client.post(target+'/attachments?revision=1', files={'files':('details.csv',b'quantity,unit price\n1200,0.50\n')})
    assert attachment.status_code == 200
    assert client.post(target+'/approvals',json={'action':'request','revision':2}).status_code == 409
    legacy = client.post(base,json={**message,'body_text':'1000 cartons at USD 1.25 each'}).json()
    content = drafts.snapshot(legacy)
    with connection() as conn:
        approved = conn.execute("""INSERT INTO email_approvals(draft_id,revision,content_hash,snapshot,status,
            requested_by,requested_at,reviewed_by,reviewed_at) VALUES(?,?,?,?,'Approved',1,?,1,?)""",
            (legacy['id'], 1, hashlib.sha256(content.encode()).hexdigest(), content, now(), now())).lastrowid
    assert client.post(f"{base}/{legacy['id']}/approvals",json={
        'action':'send','approval_id':approved,'revision':1,'confirmation':'SEND LIVE',
    }).status_code == 409
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM email_send_attempts').fetchone()[0] == 0
    ordinary = client.post(base, json=message).json()
    assert client.post(f"{base}/{ordinary['id']}/approvals",json={'action':'request','revision':1}).status_code == 200


def run_backend_process(code):
    return subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1],
                          capture_output=True, text=True, timeout=45)


def check_sqlite(conn):
    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_legacy_vendor_api_cannot_bypass_policy_or_apply_stale_changes(client):
    client.cookies.set('cp_session','match-admin')
    with connection() as conn:
        conn.execute("INSERT INTO vendors(id,code,name,status) VALUES(1,'FIX','Fixture Vendor','prospect')")
        row = conn.execute('SELECT * FROM vendors WHERE id=1').fetchone()
    before = {field:row[field] for field in legacy.VENDOR_FIELDS}
    payload = {**before,'version':legacy.version(list(before.values()))}
    url = ROOT+'/legacy/vendors/1'
    bound = {'X-Expected-Trade-Database':database_fingerprint()}
    assert client.post(url,json=payload,headers={'X-Expected-Trade-Database':'wrong'}).status_code == 409
    client.cookies.set('cp_session','match-owner')
    assert client.post(url,json=payload,headers=bound).status_code == 403
    client.cookies.set('cp_session','match-admin')
    assert client.post(url,json={**payload,'status':'active'},headers=bound).status_code == 409
    rule = {'stock_quarantine':'Block','unverified_catalog':'Block','reason':'Exercise legacy policy boundary',
            'protected_actions':{'supplier_qualification':'Block'}}
    assert client.post(ROOT+'/compliance/policy',json=rule).status_code == 200
    assert client.post(url,json={**payload,'status':'onboarding'},headers=bound).json()['detail']['evaluation_id']
    assert client.post(ROOT+'/compliance/policy',json={**rule,'protected_actions':{}}).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda status:client.post(url,json={**payload,'status':status},headers=bound),
                                ('onboarding','blocked')))
    assert sorted(r.status_code for r in results) == [200,409]
    applied = results.index(next(r for r in results if r.status_code == 200))
    status = ('onboarding','blocked')[applied]
    assert client.post(url,json={**payload,'status':status},headers=bound).json() == {'changed':False}
    with connection() as conn:
        assert conn.execute('SELECT status FROM vendors WHERE id=1').fetchone()[0] == status
        assert conn.execute("SELECT count(*) FROM discovery_activity WHERE action='Supplier profile updated'").fetchone()[0] == 1


@mark.parametrize('port_code', [None, ''])
def test_add_buyer_with_country_and_no_freight_lanes_can_enter_matching(client, port_code):
    client.cookies.set('cp_session', 'match-admin')
    headers = {'X-Expected-Trade-Database': database_fingerprint()}
    url = ROOT + '/legacy/buyers'
    buyer = {
        'name': 'First Buyer Without a Lane',
        'country': 'DEU',
        'city': 'Hamburg',
        'port_code': port_code,
        'interests': [],
        'choice_pref': 'mixed',
        'incoterm': 'CFR',
        'contact': {'name': 'Fixture Buyer', 'email': 'first-buyer@example.invalid', 'language': 'EN', 'register': 'Formal'},
    }
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM freight_lanes').fetchone()[0] == 0
    for invalid in ({**buyer, 'country': None}, {**buyer, 'country': 'Unrecognized country'},
                    {**buyer, 'port_code': 'MISSING'}):
        assert client.post(url, headers=headers, json=invalid).status_code == 422
    response = client.post(url, headers=headers, json=buyer)
    assert response.status_code == 200, response.text
    with connection() as conn:
        created = conn.execute('SELECT id,country,port_code,is_demo FROM buyers WHERE name=?', (buyer['name'],)).fetchone()
        assert tuple(created)[1:] == ('Germany', None, 0)
        assert conn.execute('SELECT email FROM contacts WHERE buyer_id=?', (created['id'],)).fetchone()[0] == buyer['contact']['email']
    assert create_requirement(client, buyer_id=created['id'])


def test_older_buyer_creation_payload_can_infer_country_from_port(client):
    client.cookies.set('cp_session', 'match-admin')
    headers = {'X-Expected-Trade-Database': database_fingerprint()}
    with connection() as conn:
        conn.execute("INSERT INTO freight_lanes VALUES('DEHAM','Hamburg','Germany','EU',100,5,1)")
    buyer = {
        'name': 'Legacy Port Only Buyer',
        'port_code': 'DEHAM',
        'interests': [],
        'choice_pref': 'mixed',
        'incoterm': 'FOB',
        'contact': {'name': 'Fixture Buyer', 'email': 'port-only@example.invalid', 'language': 'EN', 'register': 'Formal'},
    }
    response = client.post(ROOT + '/legacy/buyers', headers=headers, json=buyer)
    assert response.status_code == 200, response.text
    with connection() as conn:
        assert tuple(conn.execute('SELECT country,port_code FROM buyers WHERE name=?', (buyer['name'],)).fetchone()) == ('Germany', 'DEHAM')


def test_legacy_freight_accounts_and_contacts_use_guarded_transactions(client):
    client.cookies.set('cp_session','match-admin')
    bound = {'X-Expected-Trade-Database':database_fingerprint()}
    with connection() as conn:
        conn.execute("INSERT INTO freight_lanes VALUES('FIX','Port','Country','Region',100,5,1)")
        conn.execute("INSERT INTO origins VALUES('Fixture City',20)")
        contact = conn.execute('SELECT id,name,email,language,register FROM contacts WHERE buyer_id=1').fetchone()
        account = conn.execute('SELECT role,active,password_hash FROM users WHERE id=2').fetchone()
    freight = {'version':legacy.version([[['FIX','100.0',5,1]],[['Fixture City','20.0']]]),
               'lanes':[{'code':'FIX','rate':150,'transit_days':6,'active':True}],
               'origins':[{'city':'Fixture City','rate':25}]}
    account_change = {'version':legacy.version(list(account)),'role':'sales','active':False}
    address = {'version':legacy.version(list(contact)[1:]),'name':contact['name'],'email':'edited@example.invalid',
               'language':contact['language'],'register':contact['register']}
    contact_path = ROOT+f"/legacy/buyers/1/contacts/{contact['id']}"
    policy = {'stock_quarantine':'Block','unverified_catalog':'Block','reason':'Block legacy fixture writes',
              'protected_actions':{'agent_configuration':'Block','buyer_requirement_approval':'Block'}}
    assert client.post(ROOT+'/compliance/policy',json=policy).status_code == 200
    for path, body in ((ROOT+'/legacy/freight',freight),(ROOT+'/legacy/users/2',account_change),(contact_path,address)):
        assert client.post(path,json=body,headers=bound).json()['detail']['evaluation_id']
    assert client.post(ROOT+'/compliance/policy',json={**policy,'protected_actions':{}}).status_code == 200
    for path, body in ((ROOT+'/legacy/freight',freight),(ROOT+'/legacy/users/2',account_change),(contact_path,address)):
        response = client.post(path,json=body,headers=bound)
        assert response.status_code == 200, response.text
    with connection() as conn:
        check_sqlite(conn)
        assert conn.execute("SELECT rate_40hc_usd FROM freight_lanes WHERE code='FIX'").fetchone()[0] == 150
        assert not conn.execute('SELECT 1 FROM sessions WHERE user_id=2').fetchone()
        assert conn.execute('SELECT email FROM contacts WHERE id=?',(contact['id'],)).fetchone()[0] == 'edited@example.invalid'
    activity = {'request_id':'11111111-1111-4111-8111-111111111111','kind':'rfq',
                'line':'Shipping Box','qty':100,'at':'2026-01-01'}
    path = ROOT+'/legacy/buyers/1/activity'
    assert client.post(path,json=activity,headers=bound).json() == {'changed':True}
    assert client.post(path,json=activity,headers=bound).json() == {'changed':False}
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM buyer_events WHERE buyer_id=1').fetchone()[0] == 1


def test_inventory_publication_process_recovery(client, monkeypatch):
    client.cookies.set('cp_session', 'match-admin')
    proposal = run_supplier_chain(client, monkeypatch, 1, 'INVENTORY-CRASH', inventory_drill=True)
    proposal_id = proposal['id']
    requirement = create_requirement(client)
    job = run_job(client, requirement)
    assert job['status'] == 'Completed'
    with connection() as conn:
        # Acknowledge setup events before isolating the approval handoff.
        conn.execute('UPDATE buyer_match_events SET processed=1')
        initial = tuple(conn.execute('SELECT data,source,updated_at FROM catalog_products').fetchone())

    imports = ("import os\nfrom agents.supplier_stock_monitor import workflow\n"
               "from agents.supplier_discovery.storage import connection\n")
    fields = ['quantity','quantity_unit','availability','price','currency','price_unit']
    approve = f" workflow.approve_proposal(c,{proposal_id},{fields!r},1,{proposal['version']},'Inventory recovery fixture')\n"
    begin = "with connection() as c:\n c.execute('BEGIN IMMEDIATE')\n"
    trigger = (" c.create_function('fixture_exit',0,lambda:os._exit(84))\n"
               " c.execute('CREATE TEMP TRIGGER fixture_stock AFTER INSERT ON stock_events BEGIN SELECT fixture_exit(); END')\n")
    for point, body in [(82,"os._exit(82)"),(83,begin+" os._exit(83)"),
                        (84,begin+trigger+approve),(84,begin+trigger+approve)]:
        crashed = run_backend_process(imports+body)
        assert crashed.returncode == point, crashed.stderr
        recovered = run_backend_process(imports+"workflow.recover()")
        assert recovered.returncode == 0, recovered.stderr
        with connection() as conn:
            check_sqlite(conn)
            assert conn.execute('SELECT status FROM stock_proposals WHERE id=?',(proposal_id,)).fetchone()[0] == 'Pending'
            assert conn.execute('SELECT count(*) FROM stock_events WHERE proposal_id=?',(proposal_id,)).fetchone()[0] == 0
            assert tuple(conn.execute('SELECT data,source,updated_at FROM catalog_products').fetchone()) == initial

    committed = run_backend_process(imports+begin+approve+"os._exit(85)")
    assert committed.returncode == 85, committed.stderr
    with connection() as conn:
        check_sqlite(conn)
        after = tuple(conn.execute('SELECT data,source,updated_at FROM catalog_products').fetchone())
        assert after != initial
        assert conn.execute("SELECT count(*) FROM buyer_match_events WHERE processed=0").fetchone()[0] > 0
    retry = run_backend_process(imports+"workflow.recover()\n"+begin+approve)
    assert retry.returncode == 0, retry.stderr

    interrupted_handoff = run_backend_process(
        imports+"from contextlib import contextmanager\nfrom agents.buyer_matching import service\n"
        "@contextmanager\ndef interrupted():\n with connection() as c:\n"
        "  c.create_function('fixture_exit',0,lambda:os._exit(86))\n"
        "  c.execute('CREATE TEMP TRIGGER fixture_invalidation AFTER INSERT ON buyer_match_invalidations BEGIN SELECT fixture_exit(); END')\n"
        "  yield c\nservice.connection=interrupted\nservice.synchronize()")
    assert interrupted_handoff.returncode == 86, interrupted_handoff.stderr
    with connection() as conn:
        check_sqlite(conn)
        assert conn.execute('SELECT count(*) FROM buyer_match_invalidations WHERE job_id=?',(job['id'],)).fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM buyer_match_events WHERE processed=0').fetchone()[0] > 0
    for _ in range(2):
        reconcile = run_backend_process('from agents.buyer_matching import service; service.synchronize()')
        assert reconcile.returncode == 0, reconcile.stderr
    with connection() as conn:
        check_sqlite(conn)
        assert tuple(conn.execute('SELECT data,source,updated_at FROM catalog_products').fetchone()) == after
        recovered_proposal = conn.execute("""SELECT p.status,p.version,r.status request_status
            FROM stock_proposals p JOIN stock_messages m ON m.id=p.message_id
            JOIN stock_requests r ON r.id=m.request_id WHERE p.id=?""",(proposal_id,)).fetchone()
        assert tuple(recovered_proposal) == ('Approved',proposal['version']+1,'Completed')
        assert conn.execute('SELECT count(*) FROM stock_events WHERE proposal_id=?',(proposal_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM stock_audit WHERE proposal_id=? AND action='Inventory update approved'",(proposal_id,)).fetchone()[0] == 1
        assert conn.execute('SELECT count(*) FROM buyer_match_invalidations WHERE job_id=?',(job['id'],)).fetchone()[0] == 1
        assert conn.execute('SELECT count(*) FROM buyer_match_events WHERE processed=0').fetchone()[0] == 0


def test_matching_recovers_from_actual_worker_exit(client, monkeypatch):
    client.cookies.set('cp_session', 'match-admin')
    seed_offer(1, 1200)
    user = {'id':1, 'role':'admin'}
    requirement = create_requirement(client)
    job = matching_service.enqueue(requirement, user)
    job_id = job['id']
    def status():
        return client.get(f'/api/v1/buyer-matching/jobs/{job_id}').json()
    assert status()['status'] == 'Queued'
    before_claim = run_backend_process(
        "import os\nfrom agents.buyer_matching import service\n"
        f"service.connection=lambda:os._exit(72)\nservice.run({job_id})")
    assert before_claim.returncode == 72, before_claim.stderr
    assert status()['status'] == 'Queued'
    interrupted = run_backend_process(
        "import os\nfrom agents.buyer_matching import service\n"
        "async def interrupt(*args): os._exit(73)\n"
        f"service.execute=interrupt\nservice.run({job_id})")
    assert interrupted.returncode == 73, interrupted.stderr
    assert status()['status'] == 'Running'
    recovered = run_backend_process("from agents.buyer_matching import service; service.recover()")
    assert recovered.returncode == 0, recovered.stderr
    assert status()['stage'] == 'Interrupted'
    monkeypatch.setattr(matching_service, 'run', lambda _: None)
    assert client.post(f'/api/v1/buyer-matching/jobs/{job_id}/retry').status_code == 200
    command = f"from agents.buyer_matching import service; service.run({job_id})"
    resumed = run_backend_process(command+"; import os; os._exit(75)")
    assert resumed.returncode == 75, resumed.stderr
    done = status()
    assert done['status'] == 'Completed', done
    assert len(done['candidates']) == 1
    replay = run_backend_process(command)
    assert replay.returncode == 0, replay.stderr
    assert status()['candidates'] == done['candidates']


def test_queued_worker_rechecks_changed_policy_and_role(client):
    client.cookies.set('cp_session', 'match-admin')
    seed_offer(1, 1200)
    user = {'id':1,'role':'admin'}
    requirement = create_requirement(client)
    job = matching_service.enqueue(requirement, user)
    policy = {'stock_quarantine':'Block','unverified_catalog':'Block','reason':'Block stale worker claims',
              'protected_actions':{'buyer_matching':'Block'}}
    assert client.post(ROOT+'/compliance/policy',json=policy).status_code == 200
    matching_service.run(job['id'])
    state = client.get(f"/api/v1/buyer-matching/jobs/{job['id']}").json()
    assert state['status'] == 'Failed' and not state['candidates']
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        with raises(HTTPException) as blocked:
            api.enforce_action(conn, 'inventory_approval', 'fixture', 2, [1])
        assert blocked.value.status_code == 403
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute("UPDATE buyers SET name='Uncommitted fixture change' WHERE id=1")
        with raises(HTTPException) as blocked:
            api.enforce_action(conn, 'buyer_matching', 'rollback-fixture', 1, [1])
        assert blocked.value.status_code == 409
    with connection() as conn:
        assert conn.execute('SELECT name FROM buyers WHERE id=1').fetchone()[0] == 'QA Sourcing Buyer'
        assert conn.execute("SELECT 1 FROM ops_evaluations WHERE source_ref='action:buyer_matching:rollback-fixture'").fetchone()


def test_send_claim_worker_exit_recovers_without_resubmitting(client, monkeypatch):
    client.cookies.set('cp_session', 'match-admin')
    monkeypatch.setattr(drafts, 'config', lambda: {'from':'admin@example.invalid','live_ready':True})
    base = '/api/v1/stock/drafts'
    draft = client.post(base,json={'sender':'admin@example.invalid','subject':'Schedule update','body_text':'Meeting confirmed.',
                                    'recipients':[{'recipient_type':'to','email_address':'buyer@example.invalid'}]}).json()
    path = f"{base}/{draft['id']}/approvals"
    pending = client.post(path,json={'action':'request','revision':1}).json()
    approval = {'approval_id':pending['id'],'revision':1}
    assert client.post(path,json={**approval,'action':'approve'}).status_code == 200
    send = {**approval,'action':'send','confirmation':'SEND LIVE'}
    before_claim = run_backend_process(
        "import os\nfrom agents.supplier_stock_monitor import drafts\n"
        "drafts.config=lambda:{'from':'admin@example.invalid','live_ready':True}\n"
        "drafts.require_release_binding=lambda *args:os._exit(76)\n"
        f"drafts.approval_action({draft['id']},drafts.ApprovalAction.model_validate({send!r}),{{'id':1}})")
    assert before_claim.returncode == 76, before_claim.stderr
    assert client.get(path).json()[0]['status'] == 'Approved'
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM email_send_attempts').fetchone()[0] == 0
    interrupted = run_backend_process(
        "import os\nfrom agents.supplier_stock_monitor import drafts\n"
        "drafts.config=lambda:{'from':'admin@example.invalid','live_ready':True}\n"
        "drafts.ResendOutbound.submit=lambda *args:os._exit(74)\n"
        f"drafts.approval_action({draft['id']},drafts.ApprovalAction.model_validate({send!r}),{{'id':1}})")
    assert interrupted.returncode == 74, interrupted.stderr
    assert client.get(path).json()[0]['status'] == 'Sending'
    with connection() as conn:
        conn.execute("UPDATE email_send_attempts SET submitted_at='2001-01-01T00:00:00Z' WHERE approval_id=?", (pending['id'],))
    restarted = run_backend_process('from agents.supplier_stock_monitor import drafts; drafts.migrate()')
    assert restarted.returncode == 0, restarted.stderr
    def forbidden(*args):
        raise AssertionError('Restart must not submit again')
    monkeypatch.setattr(drafts.ResendOutbound, 'submit', forbidden)
    first = client.post(path,json=send).json()
    assert first['status'] == 'Submission Outcome Unknown'
    assert sum(a['action']=='Recovery marked submission outcome unknown' for a in first['audit']) == 1
    assert client.post(path,json=send).json() == first
    with connection() as conn:
        assert conn.execute('SELECT count(*) FROM email_send_attempts').fetchone()[0] == 1


def test_multi_allocation_quote_and_exact_email_binding(client, monkeypatch):
    client.cookies.set('cp_session', 'match-admin')
    trace = 'OPS-LIFECYCLE'
    suppliers = [run_supplier_chain(client, monkeypatch, vendor, trace) for vendor in (1,2)]
    with connection() as conn:
        buyer_lead, _ = save_buyer_lead(conn, {'company':'QA Sourcing Buyer','website':'https://packager.invalid/','country':'Germany'},
                                       trace+':buyer','Public research',
                                       [{'quote':'QA Sourcing Buyer packages food products.'}])
    buyer_review = client.post(f'/api/v1/buyer-discovery/leads/{buyer_lead}/review',
                              json={'action':'approve','linked_buyer_id':1,'note':trace})
    assert buyer_review.status_code == 200, buyer_review.text
    matching = '/api/v1/buyer-matching'
    settings = client.get(matching+'/settings').json()['settings']
    assert client.post(matching+'/settings', json={**settings, 'ranking_approved':True}).status_code == 200
    actions = {'buyer_matching':'Needs Review','shortlist_approval':'Block','commercial_outbound':'Block',
               'rfq_progression':'Needs Review'}
    guard = {'stock_quarantine':'Block','unverified_catalog':'Block','quote_authorization':'Allow',
             'reason':'Controlled workflow policy','protected_actions':actions}
    rfq = client.post('/api/v1/buyer-rfq/rfqs', json={
        'source_id':trace,'company':'QA Sourcing Buyer','email':'buyer@example.invalid',
        'message':'Fixture RFQ for delivery to Lahore by 2099-01-01',
    }).json()
    rfq_path = f"/api/v1/buyer-rfq/rfqs/{rfq['id']}"
    source = b'Product,Material,GSM,Quantity,Unit,Dimensions\nCorrugated cartons,Corrugated board,300,1000,pcs,100 x 200 mm\n'
    extracted = client.post(rfq_path+'/upload', files={'file':('source.csv',source)}).json()
    assert client.post(ROOT+'/compliance/policy', json=guard).status_code == 200
    linked = client.post(rfq_path+'/buyer', json={'buyer_id':1,'version':extracted['workflow']['version']}).json()
    item = linked['extractions'][0]
    item['draft'].update(delivery_location='Hamburg, Germany', required_delivery_date='2099-01-01')
    corrected = client.patch(rfq_path+f"/extractions/{item['id']}", json={
        'draft':item['draft'],'rejected':[],'note':'Clarify delivery from original RFQ','version':0,
    })
    assert corrected.status_code == 200, corrected.text
    def review_gate(path, body):
        result = client.post(path, json=body)
        assert result.status_code == 409, result.text
        case = result.json()['detail']['evaluation_id']
        assert client.post(ROOT+f'/compliance/evaluations/{case}/review',
                           json={'action':'Approve','reason':'Controlled transition reviewed'}).status_code == 200
        result = client.post(path, json=body)
        assert result.status_code == 200, result.text
        return result.json()
    ready = review_gate(rfq_path+'/decision', {'extraction_id':item['id'],'version':1,'action':'approve'})
    for state in ('Under Review', 'Ready for Matching'):
        ready = review_gate(rfq_path+'/state', {'state':state,'version':ready['workflow']['version']})
    handoff = '/api/v1/stock/workflow-console'
    first_handoff = client.post(handoff, json={'rfq_id':rfq['id']}).json()
    assert client.post(handoff, json={'rfq_id':rfq['id']}).json()['event_id'] == first_handoff['event_id']
    assert client.get(handoff).json()['jobs'][0]['assessment_id']
    imported = client.post(matching+'/requirements/import',json={'source_type':'rfq','source_id':rfq['id']})
    assert imported.status_code == 200, imported.text
    requirement = imported.json()['items'][0]['id']
    blocked = client.post(matching+'/run', json={'requirement_ids':[requirement]})
    assert blocked.status_code == 409
    review = blocked.json()['detail']['evaluation_id']
    assert client.post(ROOT+f'/compliance/evaluations/{review}/review',
                       json={'action':'Approve','reason':'Controlled matching request reviewed'}).status_code == 200
    job = run_job(client, requirement)
    shortlist = client.post(matching+'/shortlists', json={
        'job_id':job['id'], 'candidate_ids':[c['id'] for c in job['candidates']], 'reason':'Two compatible suppliers',
    }).json()
    review_path = matching+f"/shortlists/{shortlist['id']}/review"
    approval = {'action':'Approve','version':shortlist['version'],'reason':'Verify complete sourcing allocation'}
    assert client.post(review_path, json=approval).status_code == 409
    assert client.post(ROOT+'/compliance/policy', json={**guard, 'protected_actions':{'commercial_outbound':'Block'}}).status_code == 200
    assert client.post(review_path, json=approval).status_code == 200
    assert client.post(ROOT+'/pricing/policy', json=POLICY).status_code == 200
    candidates = {c['id']:c['offer']['catalog_id'] for c in job['candidates']}
    lines = [quote(catalog_id=candidates[a['candidate_id']], quantity=a['quantity'], selling_price='56')
             for a in shortlist['payload']['allocations']]
    assert len(lines) == 2
    payload = {'shortlist_id':shortlist['id'],'allocations':lines}
    evaluated = client.post(ROOT+'/pricing/evaluate', json=payload)
    assert evaluated.status_code == 200, evaluated.text
    evaluation = evaluated.json()
    assert evaluation['result']['decision'] == 'Allow'
    assert Decimal(evaluation['result']['calculation']['landed_cost']) == Decimal(50200)
    for altered in ([lines[0], lines[0]], [lines[0], {**lines[1], 'currency':'USD'}]):
        assert client.post(ROOT+'/pricing/evaluate', json={**payload,'allocations':altered}).json()['result']['decision'] == 'Block'
    path = ROOT+f"/pricing/evaluations/{evaluation['id']}"
    assert client.post(path+'/authorize').status_code == 200

    monkeypatch.setattr(drafts, 'config', lambda: {'from':'admin@example.invalid','live_ready':True})
    calls = []
    def accept(*args):
        calls.append(args)
        return {'id':'joined-fixture-accepted'}
    monkeypatch.setattr(drafts.ResendOutbound, 'submit', accept)
    message = {'sender':'admin@example.invalid','subject':'Fixture quote','body_text':'Reviewed internal fixture.',
               'related_business_entity':f"quote:{evaluation['id']}",
               'recipients':[{'recipient_type':'to','email_address':'buyer@example.invalid'}]}
    draft = client.post('/api/v1/stock/drafts', json=message).json()
    draft_path = f"/api/v1/stock/drafts/{draft['id']}"
    bindings = {'draft_id':draft['id'],'revision':draft['revision']}
    assert client.post(draft_path+'/approvals', json={'action':'request','revision':1}).status_code == 409
    bound = client.post(path+'/bind-draft', json=bindings)
    assert bound.status_code == 200, bound.text
    assert client.post(path+'/bind-draft', json=bindings).json()['id'] == bound.json()['id']
    changed = client.post(draft_path, json={**message,'subject':'Revised fixture quote','revision':1})
    assert changed.json()['revision'] == 2
    assert client.post(draft_path+'/approvals', json={'action':'request','revision':2}).status_code == 409
    assert client.post(path+'/bind-draft', json={**bindings,'revision':2}).status_code == 200
    attachment = client.post(draft_path+'/attachments?revision=2',
                             files={'files':('quote.txt',b'Controlled quote attachment')})
    assert attachment.status_code == 200, attachment.text
    revision = attachment.json()['revision']
    assert client.post(draft_path+'/approvals', json={'action':'request','revision':revision}).status_code == 409
    assert client.post(path+'/bind-draft', json={**bindings,'revision':revision}).status_code == 200
    target = draft_path+'/approvals'
    pending = client.post(target,json={'action':'request','revision':revision}).json()
    approval = {'approval_id':pending['id'],'revision':revision}
    assert client.post(target,json={**approval,'action':'approve'}).status_code == 200
    send = {**approval,'action':'send','confirmation':'SEND LIVE'}
    assert client.post(target,json=send).status_code == 409
    assert calls == []
    assert client.post(ROOT+'/compliance/policy', json={**guard,'protected_actions':{'commercial_outbound':'Allow'}}).status_code == 200
    assert client.post(target,json=send).status_code == 409
    assert client.post(path+'/bind-draft', json={**bindings,'revision':revision}).status_code == 200
    pending = client.post(target,json={'action':'request','revision':revision}).json()
    approval['approval_id'] = pending['id']
    assert client.post(target,json={**approval,'action':'approve'}).status_code == 200
    send.update(approval)
    with connection() as conn:
        conn.execute("UPDATE email_draft_recipients SET email_address='changed@example.invalid' WHERE message_id=?", (draft['id'],))
    assert client.post(target,json=send).status_code == 409
    with connection() as conn:
        conn.execute("UPDATE email_draft_recipients SET email_address='buyer@example.invalid' WHERE message_id=?", (draft['id'],))
        conn.execute('UPDATE email_draft_attachment_bytes SET content=?', (b'Altered attachment bytes',))
    assert client.post(target,json=send).status_code == 409
    assert calls == []
    with connection() as conn:
        conn.execute('UPDATE email_draft_attachment_bytes SET content=?', (b'Controlled quote attachment',))
    first = client.post(target,json=send)
    assert first.status_code == 200, first.text
    assert first.json()['status'] == 'Provider Accepted'
    assert first.json()['provider_id'] == 'joined-fixture-accepted'
    drafts.migrate()
    assert client.post(target,json=send).json()['status'] == 'Provider Accepted'
    assert len(calls) == 1
    outbox = client.get('/api/v1/stock/drafts/outbox/list').json()['rows']
    assert sum(row['provider_id']=='joined-fixture-accepted' for row in outbox) == 1
    assert len({supplier['stock_event'] for supplier in suppliers}) == 2
    assert len(evaluation['result']['allocations']) == len(suppliers)
    with connection() as conn:
        assert conn.execute('SELECT linked_buyer_id FROM buyer_discovery_leads WHERE id=?',(buyer_lead,)).fetchone()[0] == 1
        assert conn.execute('SELECT source_id FROM buyer_match_requirements WHERE id=?',(requirement,)).fetchone()[0] == rfq['id']
        assert conn.execute('SELECT event_id FROM buyer_intent_jobs WHERE source_id=?',(rfq['id'],)).fetchone()[0] == first_handoff['event_id']
        assert conn.execute('SELECT job_id FROM buyer_match_shortlists WHERE id=?',(shortlist['id'],)).fetchone()[0] == job['id']
        for supplier in suppliers:
            assert conn.execute('SELECT lead_id FROM qualification_jobs WHERE id=?',(supplier['qualification'],)).fetchone()[0] == supplier['supplier_lead']
            assert conn.execute('SELECT 1 FROM catalog_rows WHERE job_id=? AND published_id IS NOT NULL',(supplier['catalog_job'],)).fetchone()
            assert conn.execute('SELECT 1 FROM stock_delivery_events WHERE id=?',(supplier['stock_event'],)).fetchone()
            assert conn.execute("SELECT 1 FROM stock_proposals WHERE id=? AND status='Approved'",(supplier['stock_proposal'],)).fetchone()


def test_registered_admin_policy_price_persistence_and_idempotency(client):
    assert client.get(ROOT+'/pricing/summary').status_code == 401
    client.cookies.set('cp_session','match-owner')
    assert client.post(ROOT+'/pricing/policy', json=POLICY).status_code == 403
    client.cookies.set('cp_session','match-admin')
    assert client.post(ROOT+'/pricing/policy', json=POLICY, headers={'Origin':'https://untrusted.invalid'}).status_code == 403
    assert client.get(ROOT+'/pricing/summary').json()['status'] == 'Setup Required'
    seed_offer()
    assert client.post(ROOT+'/pricing/policy', json=POLICY).status_code == 200
    url = ROOT+'/pricing/evaluate'
    response = client.post(url, json=quote())
    assert response.status_code == 200, response.text
    record = response.json()
    assert record['result']['decision'] == 'Needs Review'
    calculated = record['result']['calculation']
    assert calculated['landed_cost'] == '5100'
    assert Decimal(calculated['gross_margin_pct']) == Decimal(400)/5500*100  # 7.27 %: inside 7-12 but below the minimum of 9
    assert Decimal(calculated['markup_pct']) == Decimal(400)/5100*100
    assert client.post(url, json=quote()).json()['id'] == record['id']
    review = ROOT+f"/pricing/evaluations/{record['id']}/review"
    assert client.post(review, json={'action':'Approve','reason':'Authorized fixture exception'}).status_code == 200
    api.migrate()
    assert client.get(ROOT+'/pricing/history?view=pending').json()['total'] == 0
    assert client.get(ROOT+'/pricing/history?view=margin').json()['items'][0]['review_action'] == 'Approve'
    assert client.get(ROOT+'/pricing/audit').json()['total'] == 3
    # D-009: the owner band is 7-12 %. A minimum outside it is refused, and margins outside it are always blocked.
    assert client.post(ROOT+'/pricing/policy', json={**POLICY, 'minimum_margin':'12.1'}).status_code == 422
    above = client.post(url, json=quote(selling_price='59')).json()['result']  # 13.56 %
    assert above['decision'] == 'Block' and [f['code'] for f in above['findings']] == ['ABOVE_OWNER_MARGIN_BAND']
    below = client.post(url, json=quote(selling_price='54')).json()['result']  # 5.56 %
    assert below['decision'] == 'Block' and [f['code'] for f in below['findings']] == ['BELOW_OWNER_MARGIN_BAND']
    minimum = record['result']['findings']
    assert [f['code'] for f in minimum] == ['BELOW_MINIMUM_MARGIN'] and minimum[0]['outcome'] == 'Needs Review'


def test_policy_scan_version_and_quarantine_are_durable(client):
    client.cookies.set('cp_session','match-admin')
    seed_offer()
    with connection() as conn:
        conn.execute("UPDATE stock_messages SET status='Quarantined' WHERE id=1")
    policy = {'stock_quarantine':'Block','unverified_catalog':'Warning','reason':'Review controlled evidence inputs'}
    assert client.post(ROOT+'/compliance/policy', json=policy).status_code == 200
    scan = client.post(ROOT+'/compliance/scan').json()
    assert scan['result']['decision'] == 'Block'
    assert {f['code'] for f in scan['result']['findings']} == {'INBOUND_QUARANTINE','UNVERIFIED_CATALOG'}
    assert client.post(ROOT+'/compliance/scan').json()['correlation_id'] == scan['correlation_id']
    assert client.post(ROOT+f"/compliance/evaluations/{scan['id']}/review",
                       json={'action':'Approve','reason':'Blocked cases cannot be overridden'}).status_code == 409
    assert client.get(ROOT+'/compliance/history?view=communications').json()['total'] == 1
    assert client.post(ROOT+'/compliance/policy', json={**policy,'stock_quarantine':'Needs Review'}).status_code == 200
    second = client.post(ROOT+'/compliance/scan').json()
    assert second['policy_id'] != scan['policy_id']
    assert second['result']['decision'] == 'Needs Review'


def test_currency_moq_missing_inputs_and_expiry():
    at = datetime(2026,1,1,tzinfo=timezone.utc)
    offer = {'verified':True,'quantity':'3000','unit':'kg','moq':'1000',
             'price':'30','price_unit':'tonne','currency':'USD'}
    payload = quote(quantity='2',unit='tonnes',selling_price='3400')
    rules = pricing.PricingPolicy.model_validate(POLICY)
    check = lambda values: pricing.evaluate(pricing.Quote.model_validate(values), offer, rules, at)
    assert check(payload)['findings'][0]['code'] == 'VERIFIED_EXCHANGE_RATE_REQUIRED'
    rate = {'source_currency':'USD','rate':'100','source':'Admin configured fixture','observed_at':'2025-12-31T00:00:00Z'}
    payload['exchange_rate'] = rate
    assert Decimal(check(payload)['calculation']['supplier_cost']) == 6000
    assert check({**payload,'quantity':'0.5'})['decision'] == 'Block'
    assert check({**payload,'selling_price':'0','freight':None,'valid_until':'2025-01-01T00:00:00Z'})['decision'] == 'Block'


def test_pricing_override_rechecks_source_before_approval(client):
    client.cookies.set('cp_session', 'match-admin')
    seed_offer()
    assert client.post(ROOT+'/pricing/policy', json=POLICY).status_code == 200
    recorded = client.post(ROOT+'/pricing/evaluate', json=quote()).json()
    assert recorded['result']['decision'] == 'Needs Review'
    with connection() as conn:
        conn.execute("UPDATE stock_messages SET status='Quarantined' WHERE id=1")
    response = client.post(ROOT+f"/pricing/evaluations/{recorded['id']}/review", json={
        'action':'Approve','reason':'Original approval considered',
    })
    assert response.status_code == 409
    assert 'evidence or validity changed' in response.json()['detail']


def test_pricing_accepts_only_current_approved_shortlist_allocation(client):
    client.cookies.set('cp_session', 'match-admin')
    seed_offer(1, 1200)
    matching = '/api/v1/buyer-matching'
    settings = client.get(matching+'/settings').json()['settings']
    assert client.post(matching+'/settings', json={**settings, 'ranking_approved':True}).status_code == 200
    job = run_job(client, create_requirement(client))
    shortlist = client.post(matching+'/shortlists', json={
        'job_id':job['id'], 'candidate_ids':[job['candidates'][0]['id']], 'reason':'Verified fixture allocation',
    }).json()
    payload = quote(shortlist_id=shortlist['id'], quantity='1000', selling_price='56')
    evaluate = ROOT+'/pricing/evaluate'
    assert client.post(evaluate, json=payload).status_code == 409
    assert client.post(matching+f"/shortlists/{shortlist['id']}/review", json={
        'action':'Approve','version':shortlist['version'],'reason':'Verified fixture sourcing proposal',
    }).status_code == 200
    assert client.post(ROOT+'/pricing/policy', json=POLICY).status_code == 200
    priced = client.post(evaluate, json=payload)
    assert priced.status_code == 200, priced.text
    assert priced.json()['result']['decision'] == 'Allow'
    authorization = ROOT+f"/pricing/evaluations/{priced.json()['id']}/authorize"
    client.cookies.set('cp_session', 'match-owner')
    assert client.post(authorization).status_code == 403
    client.cookies.set('cp_session', 'match-admin')
    denied = client.post(authorization)
    assert denied.status_code == 409
    assert denied.json()['codes'] == ['COMPLIANCE_POLICY_REQUIRED']
    assert client.get(ROOT+'/compliance/history').json()['total'] == 1
    assert client.post(ROOT+'/compliance/policy', json={
        'stock_quarantine':'Block','unverified_catalog':'Block','quote_authorization':'Allow','reason':'Enable fixture quote guard',
    }).status_code == 200
    approved = client.post(authorization)
    assert approved.status_code == 200, approved.text
    assert approved.json()['decision'] == 'Allow'
    api.migrate()
    assert client.post(authorization).json() == approved.json()
    low_margin = client.post(evaluate, json={**payload, 'selling_price':'54'}).json()
    low_margin_path = ROOT+f"/pricing/evaluations/{low_margin['id']}"
    pending = client.post(low_margin_path+'/authorize')
    assert pending.status_code == 409
    assert pending.json()['decision'] == 'Needs Review'
    assert client.get(ROOT+'/compliance/summary').json()['pending'] == 0
    assert client.get(ROOT+'/compliance/history?view=pending').json()['total'] == 0
    decision = {'action':'Approve','reason':'Explicit fixture exception approved'}
    derived_guard = ROOT+f"/compliance/evaluations/{pending.json()['guard_evaluation_id']}/review"
    assert client.post(derived_guard, json=decision).status_code == 409
    assert client.post(low_margin_path+'/review', json=decision).status_code == 200
    assert client.post(low_margin_path+'/authorize').status_code == 200
    mismatch = client.post(evaluate, json={**payload, 'quantity':'100'}).json()['result']
    assert mismatch['decision'] == 'Block'
    assert any(item['code'] == 'SHORTLIST_ALLOCATION_MISMATCH' for item in mismatch['findings'])
    with connection() as conn:
        conn.execute("UPDATE stock_watch SET details=json_set(details,'$.quantity','300')")
    assert client.post(evaluate, json=payload).status_code == 409
    stale = client.post(authorization)
    assert stale.status_code == 409
    assert stale.json()['codes'] == ['SHORTLIST_UNAVAILABLE_OR_STALE']
    assert client.post(ROOT+'/compliance/policy', json={
        'stock_quarantine':'Block','unverified_catalog':'Block','quote_authorization':'Block','reason':'Pause quote authorizations',
    }).status_code == 200
    assert client.post(authorization).json()['codes'] == ['QUOTE_DISABLED_BY_POLICY']
