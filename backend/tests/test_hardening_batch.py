"""Regression tests for the 2026-11-29 hardening batch (stock monitor, discovery, catalog, qualification)."""
import asyncio
import json
import sqlite3
import time

import pytest
from fastapi import HTTPException

from test_discovery import database  # noqa: F401  (fixture)
from test_stock_monitor import stock, client, request, inbound, run, approve_send, outgoing  # noqa: F401
from agents.supplier_stock_monitor import storage, domain, communications, workflow, drafts, extraction
from agents.supplier_discovery import storage as discovery_storage


# ---------- 1. admin draft send must respect suppression ----------

def _draft(email='supplier@fixture.invalid'):
    with storage.connection() as c:
        sender = drafts.config()['from']
    return drafts.save(drafts.Draft(sender=sender, subject='Hello', body_text='Plain text body',
                                    recipients=[drafts.Recipient(recipient_type='to', email_address=email)]), 1)


@pytest.mark.parametrize('sql', [
    "UPDATE stock_contacts SET do_not_contact=1 WHERE id=1",
    "UPDATE stock_policies SET opted_out=1 WHERE vendor_id=1",
    "UPDATE stock_policies SET excluded=1 WHERE vendor_id=1",
    "INSERT INTO stock_messages(request_id,vendor_id,contact_id,direction,sender,recipient,subject,body,status,created_at) "
    "VALUES(NULL,1,1,'outgoing','a@b.invalid','supplier@fixture.invalid','s','b','Bounced','2026-01-01T00:00:00Z')",
    "INSERT INTO stock_messages(request_id,vendor_id,contact_id,direction,sender,recipient,subject,body,status,created_at) "
    "VALUES(NULL,1,1,'outgoing','a@b.invalid','supplier@fixture.invalid','s','b','Complained','2026-01-01T00:00:00Z')",
])
def test_admin_draft_send_blocked_for_suppressed_recipient(stock, sql):
    record = _draft()
    with storage.connection() as c:
        drafts.validate_sendable(c, record)  # clean recipient passes
        c.execute(sql)
        with pytest.raises(HTTPException) as caught:
            drafts.validate_sendable(c, record)
    assert caught.value.status_code == 422
    assert 'do not contact' in caught.value.detail.lower() or 'suppress' in caught.value.detail.lower()


def test_admin_draft_to_unknown_recipient_still_allowed(stock):
    record = _draft('stranger@elsewhere.invalid')
    with storage.connection() as c:
        assert drafts.validate_sendable(c, record)['to'] == ['stranger@elsewhere.invalid']


# ---------- 2. opt-out / decline wording must not auto-decline everything ----------

def test_footer_unsubscribe_does_not_opt_out(stock):
    r = request()
    approve_send(r)
    body = 'SKU: SKU1\nWe currently have 20 tons of 300 GSM board, price 50 PKR per piece.\n\n--\nAcme Boards\nTo unsubscribe click here'
    msg = inbound(r['id'], body)
    run(msg['id'])
    with storage.connection() as c:
        assert c.execute('SELECT opted_out FROM stock_policies WHERE vendor_id=1').fetchone()[0] == 0


def test_optout_with_stock_still_creates_proposal_and_flags_review(stock):
    r = request([1])
    approve_send(r)
    with storage.connection() as c:
        c.execute("INSERT INTO stock_requests(id,vendor_id,contact_id,watch_ids,scope,request_type,thread_token,status,created_by,created_at) "
                  "VALUES('other-req',1,1,'[2]','scope-other','Initial availability','CPST-other','Awaiting Reply',1,?)", (storage.now(),))
        other = {'id': 'other-req'}
    msg = inbound(r['id'], 'SKU: SKU1\nWe currently have 20 tons of 300 GSM board.\nPlease do not contact us again after this.')
    rows = run(msg['id'])
    with storage.connection() as c:
        assert c.execute('SELECT opted_out FROM stock_policies WHERE vendor_id=1').fetchone()[0] == 1
        statuses = {row[0]: row[1] for row in c.execute('SELECT id,status FROM stock_requests')}
        assert statuses[other['id']] == 'Under Review'
        assert 'Declined' not in statuses.values()
        assert c.execute("SELECT count(*) FROM stock_messages WHERE direction='outgoing' AND status IN ('Draft','Approved')").fetchone()[0] == 0
    assert any(p['product_ref'] == 'SKU1' for p in rows)


def test_partial_decline_keeps_proposal_and_open_requests(stock):
    r = request([1])
    approve_send(r)
    msg = inbound(r['id'], 'We cannot supply SKU2 this month, but SKU: SKU1\nWe currently have 20 tons of 300 GSM board.')
    rows = run(msg['id'])
    with storage.connection() as c:
        assert c.execute("SELECT status FROM stock_requests WHERE id=?", (r['id'],)).fetchone()[0] == 'Under Review'
        assert c.execute("SELECT 1 FROM stock_audit WHERE action LIKE 'Decline wording found%'").fetchone()
        assert c.execute('SELECT opted_out FROM stock_policies WHERE vendor_id=1').fetchone()[0] == 0
    assert rows


def test_strip_footer_helper():
    text = 'Stock is 5 pcs\nSent from my iPhone\nClick here to unsubscribe\n-- \nSignature stop emailing'
    assert 'unsubscribe' not in extraction.strip_footer(text)
    assert 'stop emailing' not in extraction.strip_footer(text)
    assert 'stop emailing me' in extraction.strip_footer('Please stop emailing me')


# ---------- 3. Pakistan eligibility evidence ----------

def test_blank_lead_country_uses_portal_or_vendor_country_but_never_non_pakistan(stock):
    with storage.connection() as c:
        c.execute("UPDATE discovery_leads SET country='' WHERE id=1")
        assert 'Supplier location is not evidenced as Pakistan' in domain.eligibility(c, 1, 1)
        c.execute("ALTER TABLE vendors ADD COLUMN country TEXT")
        c.execute("UPDATE vendors SET country='Pakistan' WHERE id=1")
        assert 'Supplier location is not evidenced as Pakistan' not in domain.eligibility(c, 1, 1)
        c.execute("UPDATE discovery_leads SET country='Germany' WHERE id=1")
        assert 'Supplier location is not evidenced as Pakistan' in domain.eligibility(c, 1, 1)
        c.execute("UPDATE discovery_leads SET country='pk' WHERE id=1")
        c.execute("UPDATE vendors SET country='India' WHERE id=1")
        assert 'Supplier location is not evidenced as Pakistan' in domain.eligibility(c, 1, 1)


# ---------- 6. duplicate draft with missing attachment bytes ----------

def test_duplicate_draft_with_missing_attachment_bytes_conflicts_and_rolls_back(stock):
    api = client()
    base = '/api/v1/stock/drafts'
    record = api.post(base, json={'sender': drafts.config()['from'], 'subject': 'S', 'body_text': 'B',
                                  'recipients': [{'recipient_type': 'to', 'email_address': 'x@elsewhere.invalid'}]}).json()
    upload = api.post(f"{base}/{record['id']}/attachments?revision=1", files={'files': ('hello.txt', b'Attachment test')})
    assert upload.status_code == 200, upload.text
    with storage.connection() as c:
        before = c.execute('SELECT count(*) FROM email_drafts').fetchone()[0]
        c.execute('DELETE FROM email_draft_attachment_bytes')
    revision = api.get(f"{base}/{record['id']}").json()['revision']
    response = api.post(f"{base}/{record['id']}/duplicate", json={'revision': revision})
    assert response.status_code == 409
    with storage.connection() as c:
        assert c.execute('SELECT count(*) FROM email_drafts').fetchone()[0] == before
        assert c.execute('SELECT count(*) FROM email_draft_attachments').fetchone()[0] == 1


# ---------- 7. follow-up scheduling uses the real send time ----------

def test_next_followup_is_based_on_actual_send_time(stock):
    r = request()
    approve_send(r)
    old = '2020-01-01T00:00:00Z'
    with storage.connection() as c:
        c.execute("UPDATE stock_requests SET last_sent_at=?,next_followup_at=?,status='Awaiting Reply' WHERE id=?", (old, old, r['id']))
        created = communications.followups(c)
        assert len(created) == 1
    with storage.connection() as c:
        m = c.execute("SELECT id,version FROM stock_messages WHERE request_id=? AND followup_number>0", (r['id'],)).fetchone()
    resp = client().post(f"/api/v1/stock/messages/{m['id']}/review", json={'action': 'approve', 'version': m['version'], 'note': 'QA approved'})
    assert resp.status_code == 200, resp.text
    with storage.connection() as c:
        m = storage.required(c, 'stock_messages', m['id'])
    communications.dispatch(m['id'], 1, m['version'])
    with storage.connection() as c:
        nxt = c.execute('SELECT next_followup_at FROM stock_requests WHERE id=?', (r['id'],)).fetchone()[0]
    assert domain.timestamp(nxt) > domain.timestamp(storage.now())
