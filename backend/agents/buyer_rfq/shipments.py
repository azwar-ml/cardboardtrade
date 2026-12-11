"""Manual booking and handoffs for accepted door-to-door quotations."""
from datetime import date
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from agents.export_quotes import api as exports
from core.db import connection, now
from .customer_quotes import current_quotes
from .deal_threads import deal, staff_user
from .portal import Input
from .review import event

STAGES = ('Booked', 'Picked up', 'Export cleared', 'In transit', 'Arrived at destination',
          'Released at destination', 'Out for delivery', 'Delivered')
OriginHub = Literal['Karachi Port', 'Port Qasim', 'Karachi airport']
SEA_HUBS = ('Karachi Port', 'Port Qasim')
HUBS_BY_MODE = {'sea_lcl': SEA_HUBS, 'sea_fcl': SEA_HUBS,
                'air': ('Karachi airport',), 'express': ('Karachi airport',)}
router = APIRouter(prefix='/api/v1/buyer-rfq/deal-threads')


class Booking(Input):
    quote_reference: str = Field(pattern=r'^QUOTE-[A-F0-9]{16}$')
    booking_number: str = Field(min_length=1, max_length=160)
    origin_hub: OriginHub
    confirmed_on: date
    evidence_reference: str = Field(min_length=1, max_length=240)


def bookings_for_request(conn, rfq_id):
    return conn.execute("""SELECT b.quote_reference,b.provider_name,b.booking_number,b.origin_hub,b.confirmed_on,
        b.evidence_reference,json_extract(q.payload,'$.delivery_location') destination
        FROM buyer_shipment_bookings b JOIN buyer_portal_quotes q ON q.reference=b.quote_reference
        WHERE q.rfq_id=? ORDER BY b.recorded_at,b.quote_reference""", (rfq_id,)).fetchall()


def current_stage(conn, quote_reference):
    return conn.execute("""SELECT u.status FROM buyer_shipment_milestones m
        JOIN buyer_portal_delivery_updates u ON u.id=m.delivery_update_id
        WHERE m.quote_reference=? AND u.status!='Delayed' ORDER BY u.id DESC LIMIT 1""",
        (quote_reference,)).fetchone()['status']


def staff_bookings(conn, rfq_id):
    handoffs = {}
    for row in conn.execute("""SELECT m.quote_reference,u.status,u.created_at,
        m.evidence_reference,m.carrier_release_reference FROM buyer_shipment_milestones m
        JOIN buyer_portal_delivery_updates u ON u.id=m.delivery_update_id
        WHERE u.rfq_id=? AND u.status!='Booked' ORDER BY u.id DESC""", (rfq_id,)):
        handoffs.setdefault(row['quote_reference'], []).append(dict(row))
    bookings = []
    for row in bookings_for_request(conn, rfq_id):
        current = current_stage(conn, row['quote_reference'])
        index = STAGES.index(current)
        bookings.append({**dict(row), 'stage': current, 'handoffs': handoffs.get(row['quote_reference'], []),
                         'next_stage': STAGES[index + 1] if index + 1 < len(STAGES) else None})
    return bookings


def validate_handoff(conn, rfq_id, body):
    bookings = bookings_for_request(conn, rfq_id)
    if not body.shipment_reference:
        if bookings or body.handoff_reference or body.carrier_release_reference or body.status not in (
            'Preparing', 'Dispatched', 'In transit', 'Out for delivery', 'Delivered', 'Delayed'
        ):
            raise HTTPException(422, 'Select a linked shipment for this delivery update')
        return
    if not any(row['quote_reference'] == body.shipment_reference for row in bookings):
        raise HTTPException(404, 'Shipment not found on this request')
    current = current_stage(conn, body.shipment_reference)
    if current == 'Delivered':
        raise HTTPException(409, 'This shipment was already delivered')
    if body.status == 'Delayed':
        if not body.note:
            raise HTTPException(422, 'Explain the delay to the customer')
    elif STAGES[STAGES.index(current) + 1] != body.status:
        raise HTTPException(409, 'Post the next shipment milestone in order')
    elif body.status != 'Delivered' and not body.handoff_reference:
        raise HTTPException(422, 'Record the handoff evidence reference')
    if body.status == 'Released at destination' and not body.carrier_release_reference:
        raise HTTPException(422, 'Record both the clearance and carrier release references')
    if body.status != 'Released at destination' and body.carrier_release_reference:
        raise HTTPException(422, 'Save carrier release evidence with the destination release')


@router.post('/{rfq_id}/shipments', status_code=201)
def record_booking(rfq_id: str, body: Booking, actor=Depends(staff_user)):
    if body.confirmed_on > date.today():
        raise HTTPException(422, 'Use a confirmation date on or before today')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        deal(conn, rfq_id, staff=actor)
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_shipment_bookings'").fetchone():
            raise HTTPException(503, 'Run the buyer RFQ migration to enable shipment bookings')
        quote = next((row for row in current_quotes(conn, rfq_id)
                      if row['reference'] == body.quote_reference and row['response'] == 'accepted'), None)
        if not quote:
            raise HTTPException(404, 'Accepted quotation not found on this request')
        confirmed_on = body.confirmed_on.isoformat()
        existing = conn.execute("""SELECT booking_number,origin_hub,confirmed_on,evidence_reference
            FROM buyer_shipment_bookings WHERE quote_reference=?""", (body.quote_reference,)).fetchone()
        if existing:
            if tuple(existing) != (body.booking_number, body.origin_hub, confirmed_on, body.evidence_reference):
                raise HTTPException(409, 'A booking is already recorded for this quotation')
            return {'reference': body.quote_reference}
        if confirmed_on < quote['responded_at'][:10]:
            raise HTTPException(422, 'The booking confirmation must be on or after buyer acceptance')

        sales = exports.get(conn, 'sales', quote['export_id'])
        sales_payload = json.loads(sales['payload'])
        freight_id = sales_payload['draft']['freight_id']
        freight = exports.get(conn, 'freight', freight_id)
        freight_payload = json.loads(freight['payload'])
        provider = exports.get(conn, 'provider', freight_payload['provider_id'])
        terms, shipment = json.loads(quote['payload']), freight_payload['shipment']
        if (sales['status'] != 'Approved' or freight['status'] != 'Verified' or provider['status'] != 'Approved'
            or terms['incoterm'] not in exports.DOOR_TO_DOOR_TERMS
            or any(shipment[key] != terms[key] for key in ('delivery_location', 'incoterm', 'quantity'))
            or exports.door_to_door_blockers(freight_payload, sales_payload['draft'].get('additional_charges', []))
            or not freight_payload['quoted_at'] <= confirmed_on <= freight_payload['valid_until']):
            raise HTTPException(409, 'The booking needs approved door-to-door terms and a verified freight rate valid on confirmation')
        if body.origin_hub not in HUBS_BY_MODE.get(shipment['mode'], ()):
            raise HTTPException(422, 'Use a Karachi export hub for the quoted transport mode')

        timestamp = now()
        conn.execute("""INSERT INTO buyer_shipment_bookings
            (quote_reference,freight_id,provider_name,booking_number,origin_hub,confirmed_on,evidence_reference,recorded_by,recorded_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (body.quote_reference, freight_id, json.loads(provider['payload'])['legal_name'], body.booking_number,
             body.origin_hub, confirmed_on, body.evidence_reference, actor['id'], timestamp))
        update = conn.execute("""INSERT INTO buyer_portal_delivery_updates
            (rfq_id,staff_id,status,tracking_reference,note,created_at) VALUES(?,?,'Booked','','',?) RETURNING id""",
            (rfq_id, actor['id'], timestamp)).fetchone()
        conn.execute("""INSERT INTO buyer_shipment_milestones
            (delivery_update_id,quote_reference,evidence_reference,carrier_release_reference) VALUES(?,?,?,'')""",
            (update['id'], body.quote_reference, body.evidence_reference))
        event(conn, rfq_id, 'rfq.shipment_booked', actor['id'], {'shipment_reference': body.quote_reference})
    return {'reference': body.quote_reference}
