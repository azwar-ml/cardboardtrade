"""Private buyer RFQ conversations and confirmed staff appointments."""
from base64 import b64decode
from binascii import Error as Base64Error
from datetime import date, datetime, timezone
import json
import re
from typing import Literal, Optional
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, Field

from agents.operations import quote_pilot
from agents.supplier_discovery.api import require_console
from core.db import connection, now
from .portal import Input, principal, ready, router
from .review import event

staff_router = APIRouter(prefix='/api/v1/buyer-rfq/deal-threads')
STAFF_ROLES = frozenset({'admin', 'sales', 'supplier_manager'})
ASSIGNEE_ROLES = ('sales', 'supplier_manager')
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024


def staff_user(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, STAFF_ROLES)


def deal(conn, rfq_id, *, buyer_id=None, staff=None):
    ready(conn)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_portal_thread_events'").fetchone():
        raise HTTPException(503, 'Run the buyer RFQ migration to enable conversations')
    row = conn.execute("""SELECT p.account_id,p.payload,r.buyer_company,r.created_at,
        COALESCE(w.state,'Received') state,a.user_id staff_id
        FROM buyer_portal_requests p JOIN buyer_rfqs r ON r.id=p.rfq_id
        LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=p.rfq_id
        LEFT JOIN buyer_portal_request_staff a ON a.rfq_id=p.rfq_id WHERE p.rfq_id=?""", (rfq_id,)).fetchone()
    if (not row or (buyer_id is not None and row['account_id'] != buyer_id)
        or (staff is not None and staff['role'] != 'admin' and row['staff_id'] != staff['id'])):
        raise HTTPException(404, 'Buyer request not found')
    return row


def public_event(row):
    return {'id': row['id'], 'sender': row['sender'], 'kind': row['kind'], 'created_at': row['created_at'],
            'payload': json.loads(row['payload'])}


def latest_appointment(conn, rfq_id):
    return conn.execute("""SELECT id,sender,kind,payload,created_at FROM buyer_portal_thread_events
        WHERE rfq_id=? AND kind!='message' ORDER BY id DESC LIMIT 1""", (rfq_id,)).fetchone()


def read_thread(conn, rfq_id, row):
    history = conn.execute("""SELECT id,sender,kind,payload,created_at FROM buyer_portal_thread_events
                             WHERE rfq_id=? ORDER BY id DESC LIMIT 100""", (rfq_id,)).fetchall()
    appointment = latest_appointment(conn, rfq_id)
    from .customer_quotes import public_quotes
    quotes = public_quotes(conn, rfq_id)
    request = json.loads(row['payload'])['request']
    documents = conn.execute("""SELECT id,name,sender,created_at FROM buyer_portal_documents
        WHERE rfq_id=? ORDER BY created_at,id""", (rfq_id,)).fetchall()
    delivery = conn.execute("""SELECT status,expected_date,tracking_reference,note,created_at FROM buyer_portal_delivery_updates
        WHERE rfq_id=? ORDER BY id DESC LIMIT 30""", (rfq_id,)).fetchall()
    return {'rfq_id': rfq_id, 'company': row['buyer_company'], 'state': row['state'],
            'message': request['message'], 'contact': request['contact'],
            'events': [public_event(item) for item in reversed(history)],
            'appointment': public_event(appointment) if appointment else None,
            'quote': quotes[0] if quotes else None, 'quotes': quotes,
            'documents': [dict(item) for item in documents], 'delivery': [dict(item) for item in delivery]}


@router.get('/requests/{rfq_id}')
def buyer_thread(rfq_id: str, actor=Depends(principal)):
    with connection() as conn:
        return read_thread(conn, rfq_id, deal(conn, rfq_id, buyer_id=actor['id']))


@staff_router.get('')
def staff_inbox(actor=Depends(staff_user)):
    with connection() as conn:
        ready(conn)
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_portal_request_staff'").fetchone():
            raise HTTPException(503, 'Run the buyer RFQ migration to enable conversations')
        rows = conn.execute("""SELECT r.id,r.buyer_company,r.created_at,a.user_id staff_id,u.name staff_name,
            COALESCE(w.state,'Received') state FROM buyer_portal_requests p JOIN buyer_rfqs r ON r.id=p.rfq_id
            LEFT JOIN buyer_portal_request_staff a ON a.rfq_id=p.rfq_id
            LEFT JOIN users u ON u.id=a.user_id
            LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=p.rfq_id
            WHERE (? OR a.user_id=?) ORDER BY r.created_at DESC,r.id DESC LIMIT 100""",
            (actor['role'] == 'admin', actor['id'])).fetchall()
        return {'items': [dict(row) for row in rows]}


@staff_router.get('/{rfq_id}')
def staff_thread(rfq_id: str, actor=Depends(staff_user)):
    with connection() as conn:
        row = deal(conn, rfq_id, staff=actor)
        result = read_thread(conn, rfq_id, row)
        result['staff_id'] = row['staff_id']
        if actor['role'] == 'admin':
            result['can_publish_quote'] = not quote_pilot.enabled()
            result['assignees'] = [dict(item) for item in conn.execute(
                "SELECT id,name FROM users WHERE active=1 AND role IN (?,?) ORDER BY name,id", ASSIGNEE_ROLES)]
        return result


class Assignment(Input):
    user_id: Optional[int] = Field(default=None, gt=0)


@staff_router.post('/{rfq_id}/assignment')
def assign_thread(rfq_id: str, body: Assignment, actor=Depends(staff_user)):
    if actor['role'] != 'admin':
        raise HTTPException(403, 'Super Admin assignment required')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = deal(conn, rfq_id, staff=actor)
        if body.user_id is not None and not conn.execute(
            'SELECT 1 FROM users WHERE id=? AND active=1 AND role IN (?,?)', (body.user_id, *ASSIGNEE_ROLES)
        ).fetchone():
            raise HTTPException(422, 'Select an active Sales user or Supplier Manager')
        if body.user_id != row['staff_id']:
            if body.user_id is None:
                conn.execute('DELETE FROM buyer_portal_request_staff WHERE rfq_id=?', (rfq_id,))
            else:
                conn.execute("""INSERT INTO buyer_portal_request_staff VALUES(?,?)
                    ON CONFLICT(rfq_id) DO UPDATE SET user_id=excluded.user_id""", (rfq_id, body.user_id))
            event(conn, rfq_id, 'rfq.conversation_assignment', actor['id'], {'assigned_to': body.user_id})
    return {'ok': True}


class Message(Input):
    action_key: UUID
    text: str = Field(min_length=1, max_length=3000)


class Appointment(Input):
    action_key: UUID
    expected_id: Optional[int] = Field(default=None, gt=0)
    method: Literal['call', 'meeting']
    starts_at: AwareDatetime
    duration: int = Field(default=30, ge=10, le=180)
    note: str = Field(default='', max_length=1000)
    link: str = Field(default='', max_length=500)


class Cancellation(Input):
    action_key: UUID
    expected_id: int = Field(gt=0)
    note: str = Field(min_length=1, max_length=1000)


def write_event(rfq_id, who, kind, body, *, is_staff=False):
    sender = 'staff' if is_staff else 'buyer'
    key = str(body.action_key)
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if is_staff:
            deal(conn, rfq_id, staff=who)
        else:
            deal(conn, rfq_id, buyer_id=who['id'])
        replay = conn.execute("""SELECT id,kind FROM buyer_portal_thread_events
            WHERE rfq_id=? AND sender=? AND action_key=?""", (rfq_id, sender, key)).fetchone()
        if replay:
            if replay['kind'] != kind:
                raise HTTPException(409, 'Refresh this request before trying again')
            return {'id': replay['id']}
        if isinstance(body, Message):
            payload = {'text': body.text}
        else:
            previous = latest_appointment(conn, rfq_id)
            if body.expected_id != (previous['id'] if previous else None):
                raise HTTPException(409, 'The appointment changed. Refresh before updating it.')
            if isinstance(body, Appointment):
                if (not is_staff and previous and previous['kind'] == 'appointment_confirmed'
                    and datetime.fromisoformat(json.loads(previous['payload'])['starts_at']) > datetime.now(timezone.utc)):
                    raise HTTPException(409, 'Message the trade team to reschedule your confirmed appointment')
                start = body.starts_at.astimezone(timezone.utc)
                if start <= datetime.now(timezone.utc):
                    raise HTTPException(422, 'Choose a future appointment time')
                if body.link:
                    try:
                        url = urlsplit(body.link)
                        safe = url.scheme == 'https' and url.hostname and not url.username and not url.password
                    except ValueError:
                        safe = False
                    if not is_staff or not safe:
                        raise HTTPException(422, 'Only staff may add an HTTPS meeting link')
                payload = {'starts_at': start.isoformat(), 'method': body.method, 'duration': body.duration,
                           'note': body.note, 'link': body.link}
            else:
                if not previous or previous['kind'] == 'appointment_cancelled':
                    raise HTTPException(409, 'There is no active appointment')
                payload = {'note': body.note}
        identity = who['id'] if is_staff else None
        saved = conn.execute("""INSERT INTO buyer_portal_thread_events(rfq_id,sender,actor_id,kind,payload,action_key,created_at)
             VALUES(?,?,?,?,?,?,?) RETURNING id""", (rfq_id, sender, identity, kind, json.dumps(payload), key, now())).fetchone()
        event(conn, rfq_id, 'rfq.' + kind, identity, {'thread_event_id': saved['id'], 'sender': sender})
        return {'id': saved['id']}


@router.post('/requests/{rfq_id}/messages', status_code=201)
def buyer_message(rfq_id: str, body: Message, actor=Depends(principal)):
    return write_event(rfq_id, actor, 'message', body)


@staff_router.post('/{rfq_id}/messages', status_code=201)
def staff_message(rfq_id: str, body: Message, actor=Depends(staff_user)):
    return write_event(rfq_id, actor, 'message', body, is_staff=True)


@router.post('/requests/{rfq_id}/appointments', status_code=201)
def buyer_appointment(rfq_id: str, body: Appointment, actor=Depends(principal)):
    return write_event(rfq_id, actor, 'appointment_requested', body)


@staff_router.post('/{rfq_id}/appointments', status_code=201)
def staff_appointment(rfq_id: str, body: Appointment, actor=Depends(staff_user)):
    return write_event(rfq_id, actor, 'appointment_confirmed', body, is_staff=True)


@staff_router.post('/{rfq_id}/appointments/cancel', status_code=201)
def cancel_appointment(rfq_id: str, body: Cancellation, actor=Depends(staff_user)):
    return write_event(rfq_id, actor, 'appointment_cancelled', body, is_staff=True)


class Document(Input):
    id: UUID
    name: str = Field(min_length=5, max_length=120)
    content: str = Field(max_length=4 * ((MAX_DOCUMENT_BYTES + 2) // 3))


def save_document(rfq_id, body, actor, *, is_staff):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        deal(conn, rfq_id, **({'staff': actor} if is_staff else {'buyer_id': actor['id']}))
        document_id = str(body.id)
        sender = 'staff' if is_staff else 'buyer'
        existing = conn.execute('SELECT rfq_id,sender FROM buyer_portal_documents WHERE id=?', (document_id,)).fetchone()
        if existing:
            if existing['rfq_id'] == rfq_id and existing['sender'] == sender:
                return {'id': document_id}
            raise HTTPException(409, 'Refresh the page before uploading')
        total = conn.execute('SELECT count(*) FROM buyer_portal_documents WHERE rfq_id=?', (rfq_id,)).fetchone()[0]
        if total >= 20:
            raise HTTPException(409, 'This conversation already holds 20 documents')
        try:
            content = b64decode(body.content, validate=True)
        except (Base64Error, ValueError):
            raise HTTPException(422, 'Choose a PDF file') from None
        if not body.name.lower().endswith('.pdf') or not content.startswith(b'%PDF-') or len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(422, 'Choose a PDF no larger than 5 MB')
        name = re.sub(r'[^A-Za-z0-9._ -]', '_', body.name).strip('. ') or 'document.pdf'
        conn.execute('INSERT INTO buyer_portal_documents VALUES(?,?,?,?,?,?)',
                     (document_id, rfq_id, name, sender, content, now()))
        event(conn, rfq_id, 'rfq.document_shared', actor['id'] if is_staff else None, {'document_id': document_id, 'sender': sender})
    return {'id': document_id}


def download_document(rfq_id, document_id, actor, *, is_staff):
    with connection() as conn:
        deal(conn, rfq_id, **({'staff': actor} if is_staff else {'buyer_id': actor['id']}))
        row = conn.execute('SELECT name,content FROM buyer_portal_documents WHERE rfq_id=? AND id=?',
                           (rfq_id, str(document_id))).fetchone()
        if not row:
            raise HTTPException(404, 'Document not found')
        return Response(row['content'], media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="{row["name"]}"',
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
        })


@router.post('/requests/{rfq_id}/documents', status_code=201)
def buyer_share_document(rfq_id: str, body: Document, actor=Depends(principal)):
    return save_document(rfq_id, body, actor, is_staff=False)


@staff_router.post('/{rfq_id}/documents', status_code=201)
def staff_share_document(rfq_id: str, body: Document, actor=Depends(staff_user)):
    return save_document(rfq_id, body, actor, is_staff=True)


@router.get('/requests/{rfq_id}/documents/{document_id}')
def buyer_get_document(rfq_id: str, document_id: UUID, actor=Depends(principal)):
    return download_document(rfq_id, document_id, actor, is_staff=False)


@staff_router.get('/{rfq_id}/documents/{document_id}')
def staff_get_document(rfq_id: str, document_id: UUID, actor=Depends(staff_user)):
    return download_document(rfq_id, document_id, actor, is_staff=True)


class DeliveryUpdate(Input):
    status: Literal['Preparing', 'Dispatched', 'In transit', 'Out for delivery', 'Delivered', 'Delayed']
    expected_date: Optional[date] = None
    tracking_reference: str = Field(default='', max_length=160)
    note: str = Field(default='', max_length=1000)


@staff_router.post('/{rfq_id}/delivery', status_code=201)
def update_delivery(rfq_id: str, body: DeliveryUpdate, actor=Depends(staff_user)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        deal(conn, rfq_id, staff=actor)
        conn.execute("""INSERT INTO buyer_portal_delivery_updates
            (rfq_id,staff_id,status,expected_date,tracking_reference,note,created_at) VALUES(?,?,?,?,?,?,?)""",
            (rfq_id, actor['id'], body.status, body.expected_date.isoformat() if body.expected_date else None,
             body.tracking_reference, body.note, now()))
        event(conn, rfq_id, 'rfq.delivery_updated', actor['id'], {'status': body.status})
    return {'ok': True}
