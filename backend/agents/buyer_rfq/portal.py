"""Buyer-owned accounts, quote carts and RFQ submissions."""
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import re
import secrets
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from agents.buyer_discovery.geography import buyer_market, countries, normalized
from agents.export_quotes.api import delivery_point
from agents.supplier_discovery.buyer_listings import visible_cards
from agents.supplier_discovery.portal import password_hash
from buyer_foundation.contracts import Evidence, RFQLineItem
from core.auth import trusted_client_ip
from core.db import connection, now
from .extraction import RFQExtractionDraft
from .review import event
from .storage import intake_enquiry

router = APIRouter(prefix='/api/v1/buyer-portal')
CART_LIMIT = 20


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Credentials(Input):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=128)


class Registration(Credentials):
    company: str = Field(min_length=2, max_length=160)
    country: str = Field(min_length=2, max_length=100)


def digest(value):
    return sha256(value.encode()).hexdigest()


def ready(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_portal_accounts'").fetchone():
        raise HTTPException(503, 'Buyer accounts require the buyer RFQ migration')


def throttle(request, scope, identity):
    bucket = int(datetime.now(timezone.utc).timestamp()) // 600
    address = trusted_client_ip(request) or 'shared'
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM buyer_portal_auth_limits WHERE bucket<?', (bucket - 1,))
        for key, maximum in ((digest(identity), 8), (digest('address:' + address), 80)):
            attempts = conn.execute("""INSERT INTO buyer_portal_auth_limits VALUES(?,?,?,1)
                ON CONFLICT(bucket,scope,identity) DO UPDATE SET attempts=attempts+1 RETURNING attempts""",
                (bucket, scope, key)).fetchone()[0]
            if attempts > maximum:
                conn.commit()
                raise HTTPException(429, 'Too many attempts. Try again later.')


def session(conn, account_id):
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    conn.execute('DELETE FROM buyer_portal_sessions WHERE expires_at<=?', (now(),))
    conn.execute('INSERT INTO buyer_portal_sessions VALUES(?,?,?)', (digest(token), account_id, expires))
    return {'token': token}


def principal(authorization: Optional[str] = Header(default=None)):
    if not authorization or not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}', authorization):
        raise HTTPException(401, 'Sign in as a buyer')
    key = digest(authorization[7:])
    with connection() as conn:
        ready(conn)
        account = conn.execute("""SELECT a.id,a.email,a.company,a.country FROM buyer_portal_sessions s
            JOIN buyer_portal_accounts a ON a.id=s.account_id WHERE s.digest=? AND s.expires_at>?""",
                               (key, now())).fetchone()
        if not account:
            raise HTTPException(401, 'Buyer session expired')
    return {**dict(account), 'session_key': key}


@router.post('/register', status_code=201)
def register(body: Registration, request: Request):
    email = body.email.casefold()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise HTTPException(422, 'Enter a valid email address')
    allowed, reason, _ = buyer_market(body.country)
    if not allowed:
        raise HTTPException(422, reason)
    country = countries()[normalized(body.country)]['name']
    throttle(request, 'register', email)
    salt = secrets.token_hex(16)
    encoded = f'{salt}:{password_hash(body.password, salt)}'
    with connection() as conn:
        row = conn.execute("""INSERT INTO buyer_portal_accounts(email,company,country,password_hash,created_at)
            VALUES(?,?,?,?,?) ON CONFLICT(email) DO NOTHING RETURNING id""",
                           (email, body.company, country, encoded, now())).fetchone()
        if not row:
            raise HTTPException(409, 'Use sign in if you already have an account')
        return session(conn, row['id'])


@router.post('/login')
def login(body: Credentials, request: Request):
    email = body.email.casefold()
    throttle(request, 'login', email)
    with connection() as conn:
        row = conn.execute('SELECT id,password_hash FROM buyer_portal_accounts WHERE email=?', (email,)).fetchone()
        salt, expected = row['password_hash'].split(':', 1) if row else ('0' * 32, '0' * 64)
        if not hmac.compare_digest(password_hash(body.password, salt), expected) or not row:
            raise HTTPException(401, 'Email or password is incorrect')
        return session(conn, row['id'])


@router.post('/logout')
def logout(actor=Depends(principal)):
    with connection() as conn:
        conn.execute('DELETE FROM buyer_portal_sessions WHERE digest=?', (actor['session_key'],))
    return {'ok': True}


class CartItem(Input):
    reference: Optional[str] = Field(default=None, pattern=r'^CP-[A-F0-9]{12}$')
    product: str = Field(default='', max_length=160)
    material: str = Field(default='', max_length=100)
    dimensions_mm: Optional[tuple[int, int, int]] = None
    quantity: int = Field(gt=0, le=100000000)


@router.get('/account')
def account(actor=Depends(principal)):
    with connection() as conn:
        cart = [{'id': row['id'], **json.loads(row['payload'])} for row in conn.execute(
            'SELECT id,payload FROM buyer_portal_cart WHERE account_id=? ORDER BY id', (actor['id'],))]
        requests = [dict(row) for row in conn.execute("""SELECT r.id,r.created_at,
            COALESCE(w.state,'Received') state FROM buyer_portal_requests p JOIN buyer_rfqs r ON r.id=p.rfq_id
            LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id WHERE p.account_id=? ORDER BY r.created_at DESC LIMIT 100""",
            (actor['id'],))]
    return {'email': actor['email'], 'company': actor['company'], 'country': actor['country'],
            'cart': cart, 'requests': requests}


@router.post('/cart', status_code=201)
def add_cart(body: CartItem, actor=Depends(principal)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT count(*) FROM buyer_portal_cart WHERE account_id=?', (actor['id'],)).fetchone()[0] >= CART_LIMIT:
            raise HTTPException(409, f'The quote cart holds up to {CART_LIMIT} items')
        if body.reference:
            card = next(iter(visible_cards(conn, body.reference)), None)
            if card is None:
                raise HTTPException(409, 'This listing is no longer available')
            payload = {'reference': body.reference, 'product': card['title'], 'dimensions_mm': card['size_mm'],
                       'ply': card['ply'], 'gsm': card['gsm'], 'quantity': body.quantity}
        else:
            if not body.product or not body.material or not body.dimensions_mm or any(not 1 <= axis <= 10000 for axis in body.dimensions_mm):
                raise HTTPException(422, 'Enter a product, material and three dimensions between 1 and 10,000 mm')
            payload = body.model_dump(mode='json')
        conn.execute('INSERT INTO buyer_portal_cart(account_id,payload) VALUES(?,?)', (actor['id'], json.dumps(payload)))
    return {'ok': True}


@router.delete('/cart/{item_id}')
def remove_cart(item_id: int, actor=Depends(principal)):
    with connection() as conn:
        changed = conn.execute('DELETE FROM buyer_portal_cart WHERE id=? AND account_id=?', (item_id, actor['id'])).rowcount
        if not changed:
            raise HTTPException(404, 'Cart item not found')
    return {'ok': True}


class QuoteRequest(Input):
    request_key: UUID
    delivery_location: str = Field(min_length=4, max_length=250)
    delivery_date: Optional[date] = None
    message: str = Field(default='', max_length=3000)
    contact: Literal['in_app', 'call', 'meeting'] = 'in_app'


@router.post('/requests', status_code=201)
def submit_request(body: QuoteRequest, actor=Depends(principal)):
    key = str(body.request_key)
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute('SELECT rfq_id FROM buyer_portal_requests WHERE account_id=? AND request_key=?',
                                (actor['id'], key)).fetchone()
        if previous:
            return {'rfq_id': previous['rfq_id']}
        point, country = delivery_point(body.delivery_location)
        if not point or not buyer_market(country)[0]:
            raise HTTPException(422, 'Enter the full delivery location ending in a supported market country')
        if body.delivery_date and body.delivery_date < date.today():
            raise HTTPException(422, 'Choose today or a future delivery date')
        lines = [json.loads(row['payload']) for row in conn.execute(
            'SELECT payload FROM buyer_portal_cart WHERE account_id=? ORDER BY id', (actor['id'],))]
        if not lines:
            raise HTTPException(409, 'Add an item to your quote cart first')
        references = {line['reference'] for line in lines if line.get('reference')}
        for reference in references:
            if not visible_cards(conn, reference):
                raise HTTPException(409, 'A listing is no longer available. Remove it before submitting.')
        source = f'buyer-cart:{actor["id"]}:{key}'
        note = '\n'.join(filter(None, (body.message, f'Contact preference: {body.contact}',
                          'Listing references: ' + ', '.join(sorted(references)) if references else '')))
        rfq = intake_enquiry(lambda: nullcontext(conn), {
            'id': source, 'source_type': 'buyer_portal', 'company': actor['company'],
            'email': actor['email'], 'country': countries()[country.casefold()]['name'],
            'subject': 'Buyer quote cart', 'message': note})
        rfq_id = rfq['id']
        items = []
        for line in lines:
            dims = line.get('dimensions_mm')
            evidence = Evidence(source=source, quote=json.dumps(line, ensure_ascii=False), method='buyer-entered')
            items.append(RFQLineItem(product_name=line['product'], material=line.get('material'), quantity=line['quantity'],
                         unit='pcs', gsm=line.get('gsm'), dimensions=dict(zip(('length_mm', 'width_mm', 'height_mm'), dims)) if dims else {},
                         evidence=[evidence]))
        draft = RFQExtractionDraft(buyer_name=actor['company'], delivery_location=body.delivery_location,
                                   required_delivery_date=body.delivery_date.isoformat() if body.delivery_date else None,
                                   line_items=items, parser='buyer_portal')
        stamp = now()
        conn.execute("""INSERT INTO buyer_rfq_extractions(rfq_id,attachment_name,attachment_hash,parser,draft_json,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""", (rfq_id, 'Buyer quote cart', digest(source), draft.parser, draft.model_dump_json(), stamp, stamp))
        conn.execute("UPDATE buyer_rfqs SET status='Needs Review',extraction_status='Completed' WHERE id=?", (rfq_id,))
        conn.execute("INSERT INTO buyer_rfq_workflow(rfq_id,state) VALUES(?,'Needs Review')", (rfq_id,))
        conn.execute('INSERT INTO buyer_portal_requests VALUES(?,?,?,?)',
                     (rfq_id, actor['id'], key, json.dumps({'request': body.model_dump(mode='json'), 'lines': lines})))
        conn.execute('DELETE FROM buyer_portal_cart WHERE account_id=?', (actor['id'],))
        event(conn, rfq_id, 'rfq.buyer_portal_submitted', None, {'contact': body.contact, 'line_count': len(lines)})
    return {'rfq_id': rfq_id}
