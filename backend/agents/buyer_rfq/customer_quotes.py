"""Explicit publication of an approved quotation to its bound buyer account."""
from datetime import date
import json
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import Field

from agents.export_quotes import api as quotes
from agents.operations.api import enforce_action
from agents.operations import quote_pilot
from core.db import connection, now
from .deal_threads import deal, staff_router, staff_user
from .portal import Input, principal, router
from .review import event


class Publish(Input):
    export_id: int = Field(gt=0)


class Reply(Input):
    response: Literal['accepted', 'declined']


def current_quotes(conn, rfq_id):
    if not conn.execute('SELECT 1 FROM buyer_portal_quotes WHERE rfq_id=? LIMIT 1', (rfq_id,)).fetchone():
        return []
    return conn.execute("""WITH ranked AS (
        SELECT q.reference,q.payload,q.published_at,q.response,q.responded_at,r.source_key,
               q.export_id,q.published_by,q.rowid AS quote_rowid,
               row_number() OVER (PARTITION BY r.source_key ORDER BY q.published_at DESC,q.rowid DESC) AS revision
        FROM buyer_portal_quotes q
        JOIN export_records e ON e.id=q.export_id AND e.kind='sales'
        JOIN buyer_match_shortlists s ON s.id=json_extract(e.payload,'$.draft.shortlist_id')
        JOIN buyer_match_jobs j ON j.id=s.job_id
        JOIN buyer_match_requirements r ON r.id=j.requirement_id AND r.source_id=q.rfq_id AND r.source_type='rfq'
        WHERE q.rfq_id=?
    )
    SELECT * FROM ranked WHERE revision=1 ORDER BY published_at DESC,quote_rowid DESC""", (rfq_id,)).fetchall()


def public_quotes(conn, rfq_id):
    return [{'reference': row['reference'], 'payload': json.loads(row['payload']),
             'published_at': row['published_at'], 'response': row['response'], 'responded_at': row['responded_at']}
            for row in current_quotes(conn, rfq_id)]


def approved_source(conn, rfq_id, export_id, actor):
    quotes.check_schema(conn)
    quote = quotes.get(conn, 'sales', export_id)
    payload = json.loads(quote['payload'])
    draft = quotes.SalesDraft.model_validate(payload['draft'])
    bound = conn.execute("""SELECT r.source_id,r.source_key,json_extract(r.payload,'$.product') buyer_product FROM buyer_match_shortlists s
        JOIN buyer_match_jobs j ON j.id=s.job_id JOIN buyer_match_requirements r ON r.id=j.requirement_id
        WHERE s.id=? AND r.source_type='rfq'""", (draft.shortlist_id,)).fetchone()
    if not bound or bound['source_id'] != rfq_id or not bound['buyer_product']:
        raise HTTPException(409, 'The quotation must use an approved shortlist for this buyer request')
    if quote['status'] != 'Approved' or not payload.get('approval') or quotes.sales_blockers(conn, payload, actor, export_id):
        raise HTTPException(409, 'The quotation needs a current internal approval before it can be shared')
    return quote, payload, draft, bound


@staff_router.post('/{rfq_id}/quote', status_code=201)
def publish_quote(rfq_id: str, body: Publish, actor=Depends(staff_user)):
    if actor['role'] != 'admin':
        raise HTTPException(403, 'Only Super Admin may publish a quotation')
    if quote_pilot.enabled():
        raise HTTPException(409, 'The supervised quote pilot permits internal approval only')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        deal(conn, rfq_id, staff=actor)
        quote, payload, draft, bound = approved_source(conn, rfq_id, body.export_id, actor)
        previous = next((row for row in current_quotes(conn, rfq_id) if row['source_key'] == bound['source_key']), None)
        existing = conn.execute('SELECT reference FROM buyer_portal_quotes WHERE rfq_id=? AND export_id=?',
                                (rfq_id, body.export_id)).fetchone()
        if existing:
            if not previous or previous['reference'] != existing['reference']:
                raise HTTPException(409, 'A newer quotation already replaced this version')
            return {'reference': existing['reference']}
        if previous and previous['response'] == 'accepted':
            raise HTTPException(409, 'The buyer already accepted a quotation for this product line')
        freight = json.loads(quotes.get(conn, 'freight', draft.freight_id)['payload'])
        shipment = freight['shipment']
        dates = [draft.supplier.valid_until.isoformat(), freight['valid_until']]
        if draft.fx:
            dates.append(draft.fx.valid_until.isoformat())
        terms = {'product': bound['buyer_product'], 'quantity': shipment['quantity'], 'unit': 'pcs',
                 'delivery_location': shipment['delivery_location'], 'incoterm': shipment['incoterm'],
                 'ship_date': shipment['shipment_date'], 'currency': draft.currency,
                 'total': payload['amounts']['selling_price'], 'valid_until': min(dates)}
        enforce_action(conn, 'commercial_outbound', body.export_id, actor['id'], quote['fingerprint'])
        reference = 'QUOTE-' + uuid4().hex[:16].upper()
        conn.execute("""INSERT INTO buyer_portal_quotes(reference,rfq_id,export_id,published_by,payload,published_at)
            VALUES(?,?,?,?,?,?)""", (reference, rfq_id, body.export_id, actor['id'], json.dumps(terms), now()))
        event(conn, rfq_id, 'rfq.quotation_published', actor['id'], {'reference': reference, 'export_id': body.export_id})
    return {'reference': reference}


@router.post('/requests/{rfq_id}/quote/{reference}/reply')
def reply_quote(rfq_id: str, reference: str, body: Reply, actor=Depends(principal)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        deal(conn, rfq_id, buyer_id=actor['id'])
        quote = next((row for row in current_quotes(conn, rfq_id) if row['reference'] == reference), None)
        if not quote:
            raise HTTPException(404, 'Quotation not found')
        if quote['response'] == body.response:
            return {'ok': True}
        if quote['response']:
            raise HTTPException(409, 'You already responded to this quotation')
        if body.response == 'accepted':
            if quote_pilot.enabled() or date.fromisoformat(json.loads(quote['payload'])['valid_until']) < date.today():
                raise HTTPException(409, 'This quotation cannot be accepted. Ask staff to review it.')
            admin = conn.execute("SELECT id,role FROM users WHERE id=? AND active=1 AND role='admin'",
                                 (quote['published_by'],)).fetchone()
            if not admin:
                raise HTTPException(409, 'Ask staff to verify the quotation again')
            approved_source(conn, rfq_id, quote['export_id'], dict(admin))
        conn.execute('UPDATE buyer_portal_quotes SET response=?,responded_at=? WHERE reference=?',
                     (body.response, now(), reference))
        event(conn, rfq_id, 'rfq.quotation_' + body.response, None, {'reference': reference})
    return {'ok': True}
