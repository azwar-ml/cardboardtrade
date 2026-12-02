"""Supplier accounts and versioned submissions, scoped to the canonical vendor."""
import datetime as dt
import hashlib
import html
import json
import os
import re
import secrets
import time
from decimal import Decimal
from typing import Literal, Optional
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from agents.supplier_stock_monitor import mail
from core.auth import client_ip
from .api import admin
from .onboarding import identity
from .storage import connection, now

router = APIRouter(prefix='/api/v1/supplier-portal')
COOKIE = 'cp_supplier_session'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def expires(days=0, hours=0):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=days, hours=hours)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def ready(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_profiles'").fetchone():
        raise HTTPException(503, 'Supplier portal migration is required')


def audit(conn, vendor_id, actor, action, detail=''):
    conn.execute('INSERT INTO supplier_portal_audit(vendor_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?)',
                 (vendor_id, actor, action, detail, now()))


def inventory_changed(conn, vendor_id):
    linked = conn.execute("""
       SELECT 1 FROM supplier_catalog_stock_links l JOIN supplier_portal_records r ON r.id=l.stock_id
       WHERE r.vendor_id=? LIMIT 1
    """, (vendor_id,)).fetchone()
    if linked and conn.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_match_events'").fetchone():
        conn.execute("INSERT INTO buyer_match_events(kind,reference,created_at) VALUES('inventory.supplier_portal_changed',?,?)",
                     (str(vendor_id), now()))


def limit(scope, key, maximum, seconds):
    with connection() as conn:
        ready(conn)
        bucket = int(time.time()) // seconds
        count = conn.execute("""
          INSERT INTO supplier_rate_limits VALUES(?,?,?,1)
          ON CONFLICT(scope,identity,bucket) DO UPDATE SET attempts=attempts+1 RETURNING attempts
        """, (scope, digest(key), bucket)).fetchone()[0]
    if count > maximum:
        raise HTTPException(429, 'Too many requests. Try again later.')


def email_address(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        raise HTTPException(422, 'Enter a valid email address')
    return value


def business_phone(value):
    digits = re.sub(r'\D', '', value or '')
    if digits.startswith('00'):
        digits = digits[2:]
    return '92' + digits[1:] if digits.startswith('0') and len(digits) == 11 else digits


def business_domain(value):
    try:
        value = (value or '').strip()
        return (urlsplit(value if '://' in value else 'https://' + value).hostname or '').removeprefix('www.')
    except ValueError:
        return ''


class LinkSupplier(BaseModel):
    vendor_id: Optional[int] = None
    application_id: Optional[str] = None
    discovery_id: Optional[int] = None
    company: str = Field(default='', max_length=160)
    email: str = Field(default='', max_length=254)


@router.post('/admin/link')
def link_supplier(body: LinkSupplier, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        application = conn.execute('SELECT * FROM supplier_applications WHERE id=?', (body.application_id,)).fetchone() if body.application_id else None
        lead = conn.execute('SELECT * FROM discovery_leads WHERE id=?', (body.discovery_id,)).fetchone() if body.discovery_id else None
        if (body.application_id and not application) or (body.discovery_id and not lead):
            raise HTTPException(404, 'Supplier source not found')
        linked = conn.execute('SELECT vendor_id FROM supplier_application_links WHERE application_id=?', (body.application_id,)).fetchone()
        existing = {item for item in (body.vendor_id, linked[0] if linked else None, lead['linked_vendor_id'] if lead else None) if item is not None}
        if len(existing) > 1:
            raise HTTPException(409, 'Source is linked to another supplier')
        vendor_id = next(iter(existing), None)
        company = body.company.strip() or (application['company'] if application else lead['company'] if lead else '')
        raw_email = body.email or (application['email'] if application else lead['email'] if lead else '')
        if vendor_id is not None:
            vendor = conn.execute('SELECT * FROM vendors WHERE id=?', (vendor_id,)).fetchone()
            if not vendor:
                raise HTTPException(404, 'Supplier not found')
            raw_email = raw_email or vendor['email'] or ''
        email = email_address(raw_email)
        if vendor_id is None:
            source = dict(application or lead or {})
            phone = source.get('phone_key') or business_phone(source.get('phone'))
            domain = source.get('domain') or business_domain(source.get('website'))
            registration = source.get('registration_key')
            candidates = set()
            for vendor_row in conn.execute('SELECT * FROM vendors'):
                existing_vendor = dict(vendor_row)
                if ((existing_vendor['email'] or '').strip().lower() == email
                    or identity(existing_vendor['name']) == identity(company)
                    or (phone and business_phone(existing_vendor.get('phone')) == phone)
                    or (domain and business_domain(existing_vendor.get('website')) == domain)):
                    candidates.add(existing_vendor['id'])
            if registration:
                for profile in conn.execute(RECORDS + " WHERE r.kind='company'"):
                    value = json.loads(profile['payload']).get('registration', '')
                    if identity(value) == registration:
                        candidates.add(profile['vendor_id'])
            if candidates:
                raise HTTPException(409, {'message': 'Select the existing supplier', 'vendor_ids': sorted(candidates)})
            if len(company) < 2 or not identity(company):
                raise HTTPException(422, 'Company name is required')
            vendor_id = conn.execute("INSERT INTO vendors(code,name,email,status) VALUES(?,?,?,'onboarding')",
                                     ('SUP-' + uuid4().hex, company, email)).lastrowid
        profile = conn.execute('SELECT email FROM supplier_profiles WHERE vendor_id=? OR email=?', (vendor_id, email)).fetchall()
        owned = conn.execute('SELECT email FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone()
        if profile and (len(profile) != 1 or not owned or owned['email'].lower() != email):
            raise HTTPException(409, 'Account email conflicts with an existing supplier account')
        if not owned:
            conn.execute('INSERT INTO supplier_profiles(vendor_id,email,created_at) VALUES(?,?,?)', (vendor_id, email, now()))
            audit(conn, vendor_id, actor['id'], 'Onboarding opened')
        if application and not linked:
            conn.execute('INSERT INTO supplier_application_links VALUES(?,?)', (application['id'], vendor_id))
            audit(conn, vendor_id, actor['id'], 'Application linked', application['id'])
        if lead and not lead['linked_vendor_id']:
            conn.execute('UPDATE discovery_leads SET linked_vendor_id=? WHERE id=?', (vendor_id, lead['id']))
            audit(conn, vendor_id, actor['id'], 'Discovery linked', str(lead['id']))
    return {'vendor_id': vendor_id}


def email_mode():
    """'test' and 'mock' never contact a provider. Unset follows the Stock Monitor mock mode; only 'resend' can send live."""
    mode = os.getenv('SUPPLIER_EMAIL_MODE', '').strip().lower()
    if not mode and os.getenv('STOCK_EMAIL_MODE', 'mock').strip().lower() == 'mock':
        return 'mock'
    return mode


def token_url(purpose, token):
    root = os.getenv('SUPPLIER_PUBLIC_URL', '').rstrip('/')
    url = urlsplit(root)
    if not url.hostname or url.username or url.query or url.fragment or url.path:
        raise HTTPException(503, 'Supplier public URL is not configured')
    local = url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1') and email_mode() in ('test', 'mock')
    if url.scheme != 'https' and not local:
        raise HTTPException(503, 'Supplier public URL must use HTTPS')
    return f'{root}/supplier/{"register" if purpose == "invite" else "reset-password"}?token={token}'


def deliver(payload, identifier, authorization):
    mode = email_mode()
    if mode == 'test':
        return {'id': 'test-' + identifier, 'status': 'Test accepted'}
    if mode == 'mock':
        # Same outbox as the Stock Monitor mock mode: a local .eml file, nothing leaves this machine.
        from email.message import EmailMessage
        from agents.supplier_stock_monitor.storage import folder
        doc = EmailMessage()
        doc['From'], doc['To'], doc['Subject'] = payload['from'], payload['to'][0], payload['subject']
        doc.set_content(payload['text'])
        doc.add_alternative(payload['html'], subtype='html')
        name = f'supplier-access-{identifier}.eml'
        (folder('outbox') / name).write_bytes(doc.as_bytes())
        return {'id': 'mock-' + identifier, 'status': 'Test accepted', 'outbox_file': name}
    if os.getenv('CARDBOARD_RECOVERY_MODE') == '1' or mode != 'resend':
        raise HTTPException(503, 'Supplier email delivery is disabled')
    return mail.ResendOutbound().submit(payload, 'supplier-access-' + identifier, authorization)


def invite_blockers(conn, vendor_id):
    """Who may be invited (OQ-054, decided 2026-12-02 as D-007): only suppliers an admin has approved (an approved
    application, or vendor status 'active') with evidence that they are in Pakistan. Blank countries are not evidence;
    any evidenced non-Pakistan country blocks."""
    def table(name):
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    vendor = conn.execute('SELECT * FROM vendors WHERE id=?', (vendor_id,)).fetchone()
    if not vendor:
        return ['Supplier not found.']
    approved_app = table('supplier_application_links') and conn.execute("""
      SELECT 1 FROM supplier_application_links l JOIN supplier_applications a ON a.id=l.application_id
      WHERE l.vendor_id=? AND a.status='Approved'""", (vendor_id,)).fetchone()
    blockers = []
    if vendor['status'] != 'active' and not approved_app:
        blockers.append('Only suppliers approved by an admin can be invited. Approve the application or set the supplier to active first.')
    countries = ['Pakistan'] if approved_app else []  # the public application form only accepts Pakistan
    if table('discovery_leads'):
        countries += [row[0] for row in conn.execute('SELECT country FROM discovery_leads WHERE linked_vendor_id=?', (vendor_id,))]
    if 'country' in vendor.keys():
        countries.append(vendor['country'])
    countries = [str(c).strip() for c in countries if c and str(c).strip()]
    if not countries:
        blockers.append('There is no evidence that this supplier is in Pakistan. Link its discovery lead or approved application first.')
    elif any(c.casefold() not in ('pakistan', 'pk') for c in countries):
        blockers.append('Only Pakistani suppliers can be invited.')
    return blockers


def send_access(vendor_id, purpose, actor, authorization, resend=False):
    token = secrets.token_urlsafe(32)
    url = token_url(purpose, token)
    identifier = uuid4().hex
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        profile = conn.execute("""
          SELECT p.* FROM supplier_profiles p JOIN vendors v ON v.id=p.vendor_id
          WHERE p.vendor_id=? AND v.status!='blocked'
        """, (vendor_id,)).fetchone()
        if not profile or profile['suspended'] or bool(profile['password_hash']) != (purpose == 'reset'):
            raise HTTPException(409, 'Account is not eligible for this email')
        if purpose == 'invite':
            blocked = invite_blockers(conn, vendor_id)
            if blocked:
                raise HTTPException(409, blocked[0])
        active = conn.execute("""
          SELECT id,status FROM supplier_access_tokens WHERE vendor_id=? AND purpose=? AND expires_at>?
          AND consumed_at IS NULL AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1
        """, (vendor_id, purpose, now())).fetchone()
        if active and (not resend or active['status'] in ('Queued', 'Uncertain')):
            raise HTTPException(409, 'An active or unreconciled link already exists')
        if active:
            conn.execute('UPDATE supplier_access_tokens SET revoked_at=? WHERE id=?', (now(), active['id']))
        days = min(30, max(1, int(os.getenv('SUPPLIER_INVITE_DAYS', '7'))))
        expiry = expires(days=days) if purpose == 'invite' else expires(hours=1)
        conn.execute("""
          INSERT INTO supplier_access_tokens(id,vendor_id,email,purpose,digest,expires_at,created_at,status)
          VALUES(?,?,?,?,?,?,?,'Queued')
        """, (identifier, vendor_id, profile['email'], purpose, digest(token), expiry, now()))
        audit(conn, vendor_id, actor, 'Access email queued', identifier)
    title = 'Activate your supplier account' if purpose == 'invite' else 'Reset your supplier password'
    payload = {'from': mail.config()['from'], 'to': [profile['email']], 'subject': title,
               'text': f'Cardboard Package\n\n{title}\n{url}',
               'html': f'<h1>Cardboard Package</h1><p><a href="{html.escape(url, quote=True)}">{title}</a></p>'}
    try:
        result = deliver(payload, identifier, authorization)
    except Exception as exc:
        definite = isinstance(exc, (HTTPException, ValueError)) and not isinstance(exc, mail.ProviderError)
        definite = definite or getattr(exc, 'definite_rejection', False)
        with connection() as conn:
            conn.execute('UPDATE supplier_access_tokens SET status=? WHERE id=?', ('Failed' if definite else 'Uncertain', identifier))
            audit(conn, vendor_id, actor, 'Access email failed', identifier)
        raise HTTPException(503, 'Email was not confirmed. Check the invitation history.') from None
    with connection() as conn:
        conn.execute('UPDATE supplier_access_tokens SET provider_id=?,status=? WHERE id=?',
                     (result['id'], result['status'], identifier))
        audit(conn, vendor_id, actor, 'Access email submitted', identifier)
        if result.get('outbox_file'):
            audit(conn, vendor_id, actor, 'Access email written to mock outbox', identifier + ' ' + result['outbox_file'])
    return {'id': identifier, 'status': result['status'], 'mode': email_mode(), 'outbox_file': result.get('outbox_file')}


class Invite(BaseModel):
    resend: bool = False
    authorization: str = Field(default='', max_length=20)


@router.post('/admin/vendors/{vendor_id}/invite')
def invite(vendor_id: int, body: Invite, actor=Depends(admin)):
    limit('invite', str(vendor_id), 5, 3600)
    return send_access(vendor_id, 'invite', actor['id'], body.authorization, body.resend)


@router.post('/admin/vendors/{vendor_id}/invitations/{identifier}/revoke')
def revoke(vendor_id: int, identifier: str, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        changed = conn.execute("""
          UPDATE supplier_access_tokens SET revoked_at=? WHERE vendor_id=? AND id=? AND purpose='invite'
          AND consumed_at IS NULL AND revoked_at IS NULL
        """, (now(), vendor_id, identifier)).rowcount
        if not changed:
            raise HTTPException(404, 'Active invitation not found')
        audit(conn, vendor_id, actor['id'], 'Invitation revoked', identifier)
    return {'ok': True}


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32).hex()


class Password(BaseModel):
    password: str = Field(min_length=12, max_length=128)


class Consume(Password):
    token: str = Field(min_length=40, max_length=64)


def consume(body, purpose):
    salt = secrets.token_hex(16)
    with connection() as conn:
        ready(conn)
        row = conn.execute("""
          SELECT t.id,t.vendor_id,t.email FROM supplier_access_tokens t
          JOIN supplier_profiles p ON p.vendor_id=t.vendor_id AND p.email=t.email
          JOIN vendors v ON v.id=p.vendor_id AND v.status!='blocked'
          WHERE t.digest=? AND t.purpose=? AND t.consumed_at IS NULL AND t.revoked_at IS NULL
          AND t.expires_at>? AND t.status IN ('Sent','Test accepted','Delivered','Delivery Delayed') AND p.suspended=0
          AND (p.password_hash IS NOT NULL)=?
        """, (digest(body.token), purpose, now(), purpose == 'reset')).fetchone()
        if not row:
            raise HTTPException(400, 'Access link is invalid or expired')
        password = salt + ':' + password_hash(body.password, salt)
        conn.execute('BEGIN IMMEDIATE')
        changed = conn.execute("""
          UPDATE supplier_access_tokens SET consumed_at=? WHERE id=? AND consumed_at IS NULL
          AND revoked_at IS NULL AND expires_at>? AND status IN ('Sent','Test accepted','Delivered','Delivery Delayed') AND EXISTS (
            SELECT 1 FROM supplier_profiles p JOIN vendors v ON v.id=p.vendor_id
            WHERE p.vendor_id=? AND p.suspended=0 AND p.email=? AND v.status!='blocked'
              AND (p.password_hash IS NOT NULL)=?
          )
        """, (now(), row['id'], now(), row['vendor_id'], row['email'], purpose == 'reset')).rowcount
        if not changed:
            raise HTTPException(400, 'Access link is invalid or expired')
        conn.execute('UPDATE supplier_profiles SET password_hash=?,email_verified_at=COALESCE(email_verified_at,?) WHERE vendor_id=?',
                     (password, now(), row['vendor_id']))
        conn.execute('DELETE FROM supplier_sessions WHERE vendor_id=?', (row['vendor_id'],))
        audit(conn, row['vendor_id'], None, 'Invitation accepted' if purpose == 'invite' else 'Password reset')
    return {'ok': True}


@router.post('/register')
def register(body: Consume):
    return consume(body, 'invite')


@router.post('/reset-password')
def reset_password(body: Consume):
    return consume(body, 'reset')


class Address(BaseModel):
    email: str = Field(max_length=254)


class Login(Address):
    password: str = Field(max_length=128)


@router.post('/forgot-password')
def forgot(body: Address, request: Request):
    email = email_address(body.email)
    limit('reset-origin', client_ip(request), 20, 900)
    limit('reset', email, 3, 3600)
    with connection() as conn:
        profile = conn.execute('SELECT vendor_id FROM supplier_profiles WHERE email=? AND password_hash IS NOT NULL AND suspended=0', (email,)).fetchone()
    if profile:
        try:
            send_access(profile['vendor_id'], 'reset', None, 'SEND LIVE' if os.getenv('SUPPLIER_RESET_EMAIL_AUTHORIZED') == 'yes' else '', True)
        except HTTPException:
            pass
    return {'ok': True}


@router.post('/login')
def login(body: Login, request: Request, response: Response):
    email = email_address(body.email)
    limit('login-origin', client_ip(request), 60, 900)
    limit('login', email, 8, 900)
    with connection() as conn:
        profile = conn.execute('SELECT * FROM supplier_profiles WHERE email=? AND suspended=0 AND email_verified_at IS NOT NULL', (email,)).fetchone()
        salt, expected = (profile['password_hash'] if profile else '0' * 32 + ':' + '0' * 64).split(':')
        if not secrets.compare_digest(password_hash(body.password, salt), expected) or not profile:
            raise HTTPException(401, 'Invalid supplier credentials')
        token = secrets.token_urlsafe(32)
        expiration = expires(hours=12)
        conn.execute('INSERT INTO supplier_sessions VALUES(?,?,?)', (digest(token), profile['vendor_id'], expiration))
    response.set_cookie(COOKIE, token, httponly=True, secure=email_mode() not in ('test', 'mock'),
                        samesite='strict', path='/', max_age=43200)
    return {'ok': True}


def supplier(request: Request, cp_supplier_session: Optional[str] = Cookie(default=None)):
    if not cp_supplier_session or len(cp_supplier_session) != 43:
        raise HTTPException(401, 'Supplier sign-in required')
    origin = request.headers.get('origin')
    if request.method != 'GET' and origin and origin != os.getenv('SUPPLIER_PUBLIC_URL', '').rstrip('/'):
        raise HTTPException(403, 'Untrusted origin')
    with connection() as conn:
        ready(conn)
        row = conn.execute("""
          SELECT p.vendor_id,p.email,v.name FROM supplier_sessions s JOIN supplier_profiles p ON p.vendor_id=s.vendor_id
          JOIN vendors v ON v.id=p.vendor_id
          WHERE s.digest=? AND s.expires_at>? AND p.suspended=0 AND p.email_verified_at IS NOT NULL AND v.status!='blocked'
        """, (digest(cp_supplier_session), now())).fetchone()
    if not row:
        raise HTTPException(401, 'Supplier session expired')
    return dict(row)


@router.post('/logout')
def logout(response: Response, cp_supplier_session: Optional[str] = Cookie(default=None)):
    if cp_supplier_session:
        with connection() as conn:
            ready(conn)
            conn.execute('DELETE FROM supplier_sessions WHERE digest=?', (digest(cp_supplier_session),))
    response.delete_cookie(COOKIE)
    return {'ok': True}


@router.get('/me')
def me(actor=Depends(supplier)):
    with connection() as conn:
        rows = conn.execute(RECORDS + ' WHERE r.vendor_id=?', (actor['vendor_id'],)).fetchall()
    company = next((row for row in rows if row['kind'] == 'company'), None)
    evidence = any(row['kind'] == 'document' for row in rows)
    products = [row for row in rows if row['kind'] == 'product']
    company_data = json.loads(company['payload']) if company else {}
    completion = [True, evidence, *(bool(company_data.get(key)) for key in ('title', 'details', 'city', 'representative', 'phone', 'registration'))]
    return {**actor, 'verification': (company['decision'] or 'Pending review') if company else 'Profile incomplete',
            'profile_completion': round(100 * sum(completion) / len(completion)),
            'products': len(products), 'approved_products': sum(row['decision'] == 'Approved' for row in products),
            'changes_requested': sum(row['decision'] == 'Changes requested' for row in rows)}


Kind = Literal['company', 'document', 'product', 'catalog', 'stock', 'message']


class Submission(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=2, max_length=160)
    details: str = Field(default='', max_length=4000)
    parent_id: Optional[int] = None
    quantity: Optional[int] = Field(default=None, ge=0, le=1000000000)
    moq: Optional[int] = Field(default=None, ge=1, le=1000000000)
    price: Optional[str] = Field(default=None, pattern=r'^\d{1,10}(\.\d{1,6})?$')
    currency: Optional[Literal['PKR', 'USD', 'EUR', 'GBP', 'AED']] = None
    valid_until: Optional[dt.date] = None
    confirmed: Optional[dt.date] = None
    length_mm: Optional[int] = Field(default=None, ge=1, le=10000)
    width_mm: Optional[int] = Field(default=None, ge=1, le=10000)
    height_mm: Optional[int] = Field(default=None, ge=1, le=10000)
    availability: Optional[Literal['Ready stock', 'Made to order']] = None
    warehouse: str = Field(default='', max_length=160)
    lead_days: Optional[int] = Field(default=None, ge=0, le=3650)
    evidence: str = Field(default='', max_length=1000)
    category: str = Field(default='', max_length=120)
    material: str = Field(default='', max_length=120)
    gsm: Optional[int] = Field(default=None, ge=1, le=10000)
    ply: Optional[int] = Field(default=None, ge=1, le=20)
    unit_g: Optional[int] = Field(default=None, ge=1, le=100000)
    registration: str = Field(default='', max_length=100)
    tax_registration: str = Field(default='', max_length=100)
    city: str = Field(default='', max_length=100)
    country: Optional[Literal['Pakistan']] = None
    facility_address: str = Field(default='', max_length=300)
    representative: str = Field(default='', max_length=120)
    phone: str = Field(default='', max_length=40)
    website: str = Field(default='', max_length=250)
    # Structured product fields (added 2026-12-02, all optional so old payloads keep loading)
    length: Optional[float] = Field(default=None, gt=0, le=100000)
    width: Optional[float] = Field(default=None, gt=0, le=100000)
    height: Optional[float] = Field(default=None, gt=0, le=100000)
    dim_unit: Optional[Literal['mm', 'cm', 'in']] = None
    board_build: str = Field(default='', max_length=60)
    flute: str = Field(default='', max_length=40)
    # Structured stock fields (added 2026-12-02)
    unit: Optional[Literal['pieces', 'bundles', 'kg', 'tonnes']] = None
    weight_kg: Optional[float] = Field(default=None, gt=0, le=1000000)
    weight_basis: Optional[Literal['per_unit', 'per_1000']] = None
    cbm_per_1000: Optional[float] = Field(default=None, gt=0, le=100000)


RECORDS = """
  SELECT r.id,r.kind,r.vendor_id,r.parent_id,r.natural_key,v.id revision_id,v.payload,v.created_at,
   (SELECT id FROM supplier_portal_reviews WHERE revision_id=v.id ORDER BY id DESC LIMIT 1) review_id,
   (SELECT decision FROM supplier_portal_reviews WHERE revision_id=v.id ORDER BY id DESC LIMIT 1) decision,
   (SELECT reason FROM supplier_portal_reviews WHERE revision_id=v.id ORDER BY id DESC LIMIT 1) reason
  FROM supplier_portal_records r JOIN supplier_portal_revisions v ON v.record_id=r.id
    AND v.id=(SELECT max(id) FROM supplier_portal_revisions WHERE record_id=r.id)
"""


def decoded(row):
    return {**dict(row), 'payload': json.loads(row['payload'])}


def store(conn, vendor_id, kind, key, parent_id, payload, actor=None):
    if actor is None and not conn.execute("""
      SELECT 1 FROM supplier_profiles p JOIN vendors v ON v.id=p.vendor_id WHERE p.vendor_id=?
      AND p.email_verified_at IS NOT NULL AND p.suspended=0 AND v.status!='blocked'
    """, (vendor_id,)).fetchone():
        raise HTTPException(403, 'Supplier account is unavailable')
    entry = conn.execute("""
      INSERT INTO supplier_portal_records(vendor_id,kind,natural_key,parent_id) VALUES(?,?,?,?)
      ON CONFLICT(vendor_id,kind,natural_key) DO NOTHING RETURNING id
    """, (vendor_id, kind, key, parent_id)).fetchone()
    record = conn.execute('SELECT id,parent_id FROM supplier_portal_records WHERE vendor_id=? AND kind=? AND natural_key=?',
                          (vendor_id, kind, key)).fetchone()
    if record['parent_id'] != parent_id:
        raise HTTPException(409, 'Record is linked to another source')
    serialized = json.dumps(payload, sort_keys=True)
    latest = conn.execute('SELECT id,payload FROM supplier_portal_revisions WHERE record_id=? ORDER BY id DESC LIMIT 1', (record['id'],)).fetchone()
    if latest and latest['payload'] == serialized:
        return {'id': record['id'], 'revision_id': latest['id']}
    fingerprint = digest(str(latest['id'] if latest else 0) + ':' + serialized)
    revision = conn.execute('INSERT INTO supplier_portal_revisions(record_id,payload,fingerprint,created_at) VALUES(?,?,?,?)',
                            (record['id'], serialized, fingerprint, now())).lastrowid
    audit(conn, vendor_id, actor, kind + ' submitted', str(revision))
    if kind in ('company', 'product', 'stock'):
        inventory_changed(conn, vendor_id)
    return {'id': entry['id'] if entry else record['id'], 'revision_id': revision}


MM_PER_UNIT = {'mm': 1, 'cm': 10, 'in': 25.4}


def normalise_product_size(payload):
    """Keep the size the supplier typed (length/width/height + unit) and also store millimetres for matching."""
    unit = payload.get('dim_unit') or 'mm'
    if any(payload.get(k) for k in ('length', 'width', 'height')):
        payload['dim_unit'] = unit
    for axis in ('length', 'width', 'height'):
        if payload.get(axis) and not payload.get(axis + '_mm'):
            millimetres = round(payload[axis] * MM_PER_UNIT[unit])
            if not 1 <= millimetres <= 10000:
                raise HTTPException(422, 'Product ' + axis + ' must be between 1 mm and 10,000 mm')
            payload[axis + '_mm'] = millimetres


@router.get('/records')
def records(kind: Optional[Kind] = None, page: int = Query(1, ge=1, le=100000), actor=Depends(supplier)):
    with connection() as conn:
        rows = conn.execute(RECORDS + ' WHERE r.vendor_id=? AND (? IS NULL OR r.kind=?) ORDER BY r.id DESC LIMIT 26 OFFSET ?',
                            (actor['vendor_id'], kind, kind, (page - 1) * 25)).fetchall()
    return {'items': [decoded(row) for row in rows[:25]], 'more': len(rows) > 25}


def history(record_id, vendor_id=None):
    with connection() as conn:
        ready(conn)
        record = conn.execute('SELECT id FROM supplier_portal_records WHERE id=? AND (? IS NULL OR vendor_id=?)',
                              (record_id, vendor_id, vendor_id)).fetchone()
        if not record:
            raise HTTPException(404, 'Record not found')
        rows = conn.execute("""
          SELECT id,payload,created_at,
             (SELECT decision FROM supplier_portal_reviews WHERE revision_id=v.id ORDER BY id DESC LIMIT 1) decision,
             (SELECT reason FROM supplier_portal_reviews WHERE revision_id=v.id ORDER BY id DESC LIMIT 1) reason
          FROM supplier_portal_revisions v WHERE record_id=? ORDER BY id DESC LIMIT 100
        """, (record_id,)).fetchall()
    return {'items': [decoded(row) for row in rows]}


@router.get('/records/{record_id}/history')
def record_history(record_id: int, actor=Depends(supplier)):
    return history(record_id, actor['vendor_id'])


@router.get('/admin/records/{record_id}/history')
def record_history_admin(record_id: int, actor=Depends(admin)):
    return history(record_id)


@router.post('/records/{kind}')
def submit_record(kind: Literal['company', 'product', 'stock', 'message'], body: Submission, actor=Depends(supplier)):
    vendor_id = actor['vendor_id']
    key = 'profile' if kind == 'company' else body.key.strip().casefold()
    if not key or not body.title.strip() or (kind == 'message' and not body.details.strip()):
        raise HTTPException(422, 'Record fields are incomplete')
    if kind == 'company' and (body.country != 'Pakistan' or not body.city.strip() or len(body.facility_address.strip()) < 5):
        raise HTTPException(422, 'Company profile requires a Pakistani operating country, city and facility address')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if kind == 'stock':
            parent = conn.execute('SELECT id FROM supplier_portal_records WHERE id=? AND vendor_id=? AND kind=?',
                                  (body.parent_id, vendor_id, 'product')).fetchone()
            if not parent:
                raise HTTPException(404, 'Product not found')
            today = dt.datetime.now(dt.timezone.utc).date()
            if (body.quantity is None or not body.moq or not body.price or float(body.price) <= 0 or not body.currency
                or not body.valid_until or body.valid_until < today or not body.confirmed or body.confirmed > today
                or not body.availability or not body.warehouse.strip() or not body.evidence.strip()
                or not (all((body.length_mm, body.width_mm, body.height_mm)) or body.cbm_per_1000)):
                raise HTTPException(422, 'Stock requires quantity, MOQ, price, dates, carton dimensions or CBM per 1000, warehouse and confirmation evidence')
        elif body.parent_id:
            raise HTTPException(422, 'This record does not accept a parent')
        payload = body.model_dump(mode='json', exclude_none=True)
        if kind == 'product':
            normalise_product_size(payload)
        if kind == 'stock':
            payload.setdefault('unit', 'pieces')
            if payload.get('weight_kg') and not payload.get('weight_basis'):
                payload['weight_basis'] = 'per_unit'
        return store(conn, vendor_id, kind, key, body.parent_id, payload)


class FileSubmission(BaseModel):
    name: str = Field(min_length=3, max_length=140)
    content: str = Field(min_length=4, max_length=2_800_000)


@router.post('/files/{kind}')
def upload(kind: Literal['document', 'catalog'], body: FileSubmission, actor=Depends(supplier)):
    import base64
    import binascii
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from agents.supplier_catalog_intake import parsers
    from agents.supplier_stock_monitor.attachments import scan_file

    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{1,139}', body.name):
        raise HTTPException(422, 'Use a simple filename with an extension')
    limit('supplier-upload', str(actor['vendor_id']), 30, 3600)
    try:
        content = base64.b64decode(body.content, validate=True)
        if len(content) > 2 * 1024 * 1024:
            raise ValueError('File exceeds 2 MB')
        file_kind = parsers.check_file(body.name, content)
        if kind == 'document' and file_kind != 'pdf':
            raise ValueError('Company evidence must be a PDF')
        if kind == 'catalog' and file_kind not in ('csv', 'xlsx', 'pdf'):
            raise ValueError('Catalog files must be CSV, XLSX, or PDF')
        with TemporaryDirectory(prefix='supplier-scan-') as directory:
            staging = Path(directory) / ('upload.' + file_kind)
            staging.write_bytes(content)
            scan = scan_file(staging, required=os.getenv('SUPPLIER_REQUIRE_MALWARE_SCAN') == 'true'
                             or os.getenv('STOCK_ENVIRONMENT') == 'production')
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, str(exc)) from None
    fingerprint = hashlib.sha256(content).hexdigest()
    payload = {'title': body.name, 'sha256': fingerprint, 'file_kind': file_kind, 'scan_status': scan}
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('INSERT OR IGNORE INTO supplier_portal_files VALUES(?,?)', (fingerprint, content))
        return store(conn, actor['vendor_id'], kind, fingerprint, None, payload)


def file_response(revision_id, vendor_id=None, inline=False):
    with connection() as conn:
        ready(conn)
        row = conn.execute("""
          SELECT f.content,json_extract(v.payload,'$.title') name,json_extract(v.payload,'$.file_kind') file_kind
          FROM supplier_portal_revisions v JOIN supplier_portal_records r ON r.id=v.record_id
          JOIN supplier_portal_files f ON f.digest=json_extract(v.payload,'$.sha256')
          WHERE v.id=? AND r.kind IN ('catalog','document') AND (? IS NULL OR r.vendor_id=?)
        """, (revision_id, vendor_id, vendor_id)).fetchone()
    if not row:
        raise HTTPException(404, 'File not found')
    if inline and row['file_kind'] == 'pdf':
        # Admin preview only: PDF bytes shown in a sandboxed frame, never executed.
        return Response(row['content'], media_type='application/pdf', headers={
            'Content-Disposition': f'inline; filename="{row["name"]}"', 'Content-Security-Policy': 'sandbox',
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
    return Response(row['content'], media_type='application/octet-stream', headers={
        'Content-Disposition': f'attachment; filename="{row["name"]}"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    })


@router.get('/files/{revision_id}')
def download(revision_id: int, actor=Depends(supplier)):
    return file_response(revision_id, actor['vendor_id'])


@router.get('/admin/files/{revision_id}')
def download_admin(revision_id: int, inline: bool = False, actor=Depends(admin)):
    return file_response(revision_id, inline=inline)


def copy_company_location(conn, vendor_id, payload, actor_id):
    """On company approval, fill the vendor's city and address only where they are blank. Never overwrite."""
    columns = {row[1] for row in conn.execute('PRAGMA table_info(vendors)')}
    current = conn.execute('SELECT * FROM vendors WHERE id=?', (vendor_id,)).fetchone()
    if not current:
        return
    copied = []
    for column, source in (('city', 'city'), ('address', 'facility_address')):
        value = str(payload.get(source) or '').strip()
        if column in columns and value and not str(current[column] or '').strip():
            conn.execute(f'UPDATE vendors SET {column}=? WHERE id=?', (value, vendor_id))
            copied.append(column)
    if copied:
        audit(conn, vendor_id, actor_id, 'Vendor ' + ' and '.join(copied) + ' filled from approved company profile',
              ', '.join(f'{c}={str(payload.get("city" if c == "city" else "facility_address"))[:120]}' for c in copied))


class Review(BaseModel):
    revision_id: int
    decision: Literal['Approved', 'Rejected', 'Changes requested']
    reason: str = Field(min_length=1, max_length=1500)


@router.post('/admin/vendors/{vendor_id}/review')
def review(vendor_id: int, body: Review, actor=Depends(admin)):
    if not body.reason.strip():
        raise HTTPException(422, 'Enter a reason')
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute(RECORDS + ' WHERE r.vendor_id=? AND v.id=?', (vendor_id, body.revision_id)).fetchone()
        if not row:
            raise HTTPException(409, 'Review the latest supplier revision')
        company_revision = product_revision = None
        if body.decision == 'Approved' and row['kind'] == 'company':
            evidence = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='document'", (vendor_id,)).fetchall()
            if not any(item['decision'] == 'Approved' for item in evidence):
                raise HTTPException(409, 'Approve at least one business document before verifying the company')
        if body.decision == 'Approved' and row['kind'] == 'stock':
            company = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='company'", (vendor_id,)).fetchone()
            product = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='product' AND r.id=?", (vendor_id, row['parent_id'])).fetchone()
            if not company or not product or company['decision'] != 'Approved' or product['decision'] != 'Approved':
                raise HTTPException(409, 'Approve the current company and product revisions first')
            company_revision, product_revision = company['revision_id'], product['revision_id']
        previous = conn.execute('SELECT company_revision_id,product_revision_id FROM supplier_portal_reviews WHERE id=?', (row['review_id'],)).fetchone()
        if (row['decision'] == body.decision and row['reason'] == body.reason.strip()
            and previous and tuple(previous) == (company_revision, product_revision)):
            return {'ok': True}
        operation = {'company': 'supplier_qualification', 'product': 'catalog_publication',
                     'stock': 'inventory_approval'}.get(row['kind'])
        if body.decision == 'Approved' and operation:
            from agents.operations.api import enforce_action
            enforce_action(conn, operation, f'portal:{vendor_id}:{row["id"]}', actor['id'],
                           [body.revision_id, company_revision, product_revision])
        conn.execute("""
          INSERT INTO supplier_portal_reviews(revision_id,actor_id,decision,company_revision_id,product_revision_id,reason,created_at)
          VALUES(?,?,?,?,?,?,?)
        """, (body.revision_id, actor['id'], body.decision, company_revision, product_revision, body.reason.strip(), now()))
        audit(conn, vendor_id, actor['id'], body.decision + ' ' + row['kind'], str(body.revision_id))
        if body.decision == 'Approved' and row['kind'] == 'company':
            copy_company_location(conn, vendor_id, json.loads(row['payload']), actor['id'])
        if row['kind'] in ('company', 'document', 'product', 'stock'):
            inventory_changed(conn, vendor_id)
    return {'ok': True}


class Suspension(BaseModel):
    suspended: bool
    reason: str = Field(min_length=1, max_length=1000)


@router.post('/admin/vendors/{vendor_id}/suspension')
def suspend(vendor_id: int, body: Suspension, actor=Depends(admin)):
    if not body.reason.strip():
        raise HTTPException(422, 'Enter a reason')
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute('UPDATE supplier_profiles SET suspended=? WHERE vendor_id=?', (body.suspended, vendor_id)).rowcount:
            raise HTTPException(404, 'Supplier profile not found')
        if body.suspended:
            conn.execute('DELETE FROM supplier_sessions WHERE vendor_id=?', (vendor_id,))
            conn.execute('UPDATE supplier_access_tokens SET revoked_at=? WHERE vendor_id=? AND consumed_at IS NULL AND revoked_at IS NULL', (now(), vendor_id))
        audit(conn, vendor_id, actor['id'], 'Account suspended' if body.suspended else 'Account reactivated', body.reason.strip())
        inventory_changed(conn, vendor_id)
    return {'ok': True}


@router.get('/admin/vendors/{vendor_id}')
def workspace(vendor_id: int, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        vendor = conn.execute('SELECT id,name,email,status FROM vendors WHERE id=?', (vendor_id,)).fetchone()
        if not vendor:
            raise HTTPException(404, 'Supplier not found')
        profile = conn.execute('SELECT email,email_verified_at,suspended FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone()
        rows = conn.execute(RECORDS + ' WHERE r.vendor_id=? ORDER BY r.id DESC LIMIT 100', (vendor_id,)).fetchall()
        invitations = conn.execute("""
          SELECT id,email,provider_id,created_at,expires_at,
            CASE WHEN consumed_at IS NOT NULL THEN 'Accepted' WHEN revoked_at IS NOT NULL THEN 'Revoked'
                 WHEN expires_at<=? THEN 'Expired' ELSE status END state
          FROM supplier_access_tokens WHERE vendor_id=? AND purpose='invite' ORDER BY created_at DESC LIMIT 50
        """, (now(), vendor_id)).fetchall()
        events = conn.execute('SELECT actor_id,action,detail,created_at FROM supplier_portal_audit WHERE vendor_id=? ORDER BY id DESC LIMIT 50',
                              (vendor_id,)).fetchall()
        has_qualification = conn.execute("SELECT 1 FROM sqlite_master WHERE name='qualification_jobs'").fetchone()
        qualification = conn.execute("""
          SELECT j.id,j.status,j.review_status,j.report,j.finished_at FROM qualification_jobs j
          JOIN discovery_leads l ON l.id=j.lead_id WHERE l.linked_vendor_id=? AND j.kind='verification'
          ORDER BY j.id DESC LIMIT 1
        """, (vendor_id,)).fetchone() if has_qualification else None
        has_catalog = conn.execute("SELECT 1 FROM sqlite_master WHERE name='catalog_products'").fetchone()
        catalog = conn.execute("""
          SELECT id,json_extract(data,'$.name') name FROM catalog_products
          WHERE vendor_id=? AND json_extract(source,'$.demo')=0 ORDER BY id DESC LIMIT 100
        """, (vendor_id,)).fetchall() if has_catalog else []
    return {'vendor': dict(vendor), 'profile': dict(profile) if profile else None,
            'records': [decoded(row) for row in rows], 'invitations': [dict(row) for row in invitations],
            'activity': [dict(row) for row in events], 'qualification': dict(qualification) if qualification else None,
            'catalog_products': [dict(row) for row in catalog]}


@router.post('/admin/vendors/{vendor_id}/catalogs/{revision_id}/queue')
def queue_catalog(vendor_id: int, revision_id: int, actor=Depends(admin)):
    from agents.supplier_catalog_intake.api import create

    with connection() as conn:
        ready(conn)
        row = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='catalog' AND v.id=?", (vendor_id, revision_id)).fetchone()
        if not row:
            raise HTTPException(404, 'Supplier catalog revision not found')
        payload = json.loads(row['payload'])
        content = conn.execute('SELECT content FROM supplier_portal_files WHERE digest=?', (payload['sha256'],)).fetchone()
        if not content:
            raise HTTPException(404, 'Supplier file not found')
    return create(vendor_id, payload['title'], payload['file_kind'], content['content'], None, actor)


class Reply(BaseModel):
    title: str = Field(min_length=2,max_length=160)
    details: str = Field(min_length=2,max_length=4000)


@router.post('/admin/vendors/{vendor_id}/messages')
def reply(vendor_id: int, body: Reply, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute('SELECT 1 FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone():
            raise HTTPException(404, 'Supplier account not found')
        return store(conn, vendor_id, 'message', uuid4().hex, None, {**body.model_dump(), 'direction': 'Admin'}, actor['id'])


def eligible_stock(conn, at=None, fresh_days=7):
    day = (at or dt.datetime.now(dt.timezone.utc)).date()
    oldest = day - dt.timedelta(days=max(1, fresh_days) - 1)
    rows = conn.execute("""
      WITH latest AS (""" + RECORDS + """)
      SELECT stock.id,stock.vendor_id,stock.parent_id,stock.payload,stock.revision_id,stock.review_id,product.payload product,
             vendor.name supplier
      FROM latest stock JOIN latest product ON product.id=stock.parent_id AND product.vendor_id=stock.vendor_id
      JOIN latest company ON company.vendor_id=stock.vendor_id AND company.kind='company'
      JOIN supplier_profiles profile ON profile.vendor_id=stock.vendor_id
      JOIN vendors vendor ON vendor.id=stock.vendor_id
      JOIN supplier_portal_reviews approval ON approval.id=stock.review_id
        AND approval.company_revision_id=company.revision_id AND approval.product_revision_id=product.revision_id
      WHERE stock.kind='stock' AND product.kind='product' AND stock.decision='Approved'
        AND product.decision='Approved' AND company.decision='Approved'
        AND json_extract(company.payload,'$.country')='Pakistan'
        AND length(trim(COALESCE(json_extract(company.payload,'$.facility_address'),'')))>=5
        AND profile.email_verified_at IS NOT NULL AND profile.suspended=0 AND vendor.status='active'
        AND EXISTS (SELECT 1 FROM latest doc WHERE doc.vendor_id=stock.vendor_id AND doc.kind='document' AND doc.decision='Approved')
        AND json_extract(stock.payload,'$.availability')='Ready stock'
        AND json_extract(stock.payload,'$.quantity')>0
        AND CAST(json_extract(stock.payload,'$.price') AS REAL)>0
        AND json_extract(stock.payload,'$.valid_until')>=?
        AND json_extract(stock.payload,'$.confirmed') BETWEEN ? AND ?
      ORDER BY stock.id DESC
    """, (day.isoformat(), oldest.isoformat(), day.isoformat())).fetchall()
    result = []
    for row in rows:
        data = json.loads(row['payload'])
        volume = (data.get('length_mm') or 0) * (data.get('width_mm') or 0) * (data.get('height_mm') or 0) * data['quantity'] / 1_000_000_000
        info = json.loads(row['product'])
        result.append({**data, 'id': row['id'], 'vendor_id': row['vendor_id'], 'revision_id': row['revision_id'],
                       'approval_id': row['review_id'], 'product_id': row['parent_id'],
                       'product_info': {key: info.get(key) for key in ('category', 'material', 'gsm', 'ply', 'unit_g', 'board_build', 'flute',
                                                                       'length_mm', 'width_mm', 'height_mm', 'dim_unit', 'details')},
                       'product': info['title'], 'supplier': row['supplier'],
                       'dimensional_cbm': volume})
    return result


class CommercialLink(BaseModel):
    catalog_id: int = Field(gt=0)


@router.post('/admin/vendors/{vendor_id}/stock/{stock_id}/commercial-link')
def bind_stock(vendor_id: int, stock_id: int, body: CommercialLink, actor=Depends(admin)):
    from agents.operations.api import enforce_action

    with connection() as conn:
        ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        stock = next((row for row in eligible_stock(conn) if row['id'] == stock_id and row['vendor_id'] == vendor_id), None)
        if not stock:
            raise HTTPException(409, 'Review and verify this stock before linking it')
        catalog = conn.execute("""
            SELECT c.id,c.data,c.source FROM catalog_products c JOIN catalog_rows r ON r.id=c.row_id
            JOIN catalog_jobs j ON j.id=r.job_id AND j.vendor_id=c.vendor_id
            WHERE c.id=? AND c.vendor_id=? AND r.status='Published' AND r.published_id=c.id
        """, (body.catalog_id, vendor_id)).fetchone()
        if not catalog:
            raise HTTPException(404, 'Published supplier catalog product not found')
        provenance = json.loads(catalog['source'])
        if provenance.get('demo') is not False or provenance.get('identity_error') or not provenance.get('content_sha256'):
            raise HTTPException(409, 'Catalog provenance must be verified')
        if identity(json.loads(catalog['data']).get('name', '')) != identity(stock['product']):
            raise HTTPException(409, 'Catalog product and approved portal product names must match')
        current = conn.execute('SELECT catalog_id,stock_id FROM supplier_catalog_stock_links WHERE catalog_id=? OR stock_id=?',
                               (body.catalog_id, stock_id)).fetchall()
        if current:
            if len(current) == 1 and tuple(current[0]) == (body.catalog_id, stock_id):
                return {'ok': True}
            raise HTTPException(409, 'The catalog offer or stock lot is already linked')
        enforce_action(conn, 'inventory_approval', f'portal-stock:{stock_id}', actor['id'],
                       [stock['revision_id'], body.catalog_id])
        conn.execute('INSERT INTO supplier_catalog_stock_links VALUES(?,?,?,?)',
                     (body.catalog_id, stock_id, actor['id'], now()))
        audit(conn, vendor_id, actor['id'], 'Commercial stock linked', f'{stock_id} → catalog {body.catalog_id}')
        inventory_changed(conn, vendor_id)
    return {'ok': True}


def stage_monitor_update(conn, catalog_id, message, proposal_id, fields, data, actor):
    if (not catalog_id or message['simulated'] or message['direction'] != 'incoming'
        or not conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_catalog_stock_links'").fetchone()):
        return
    record = conn.execute(RECORDS + """
      JOIN supplier_catalog_stock_links link ON link.stock_id=r.id
      WHERE link.catalog_id=? AND r.kind='stock' AND r.vendor_id=?
    """, (catalog_id, message['vendor_id'])).fetchone()
    if not record:
        return
    payload = json.loads(record['payload'])
    payload['evidence'] = f'Stock Monitor proposal {proposal_id}, supplier message {message["id"]}'
    observed = (message.get('source_at') or message['created_at'])[:10]
    if 'availability' in fields and data['availability'] == 'Unavailable':
        payload['quantity'] = 0
    elif {'availability', 'quantity', 'quantity_unit', 'price', 'price_unit', 'currency'} <= set(fields) and (
        data['availability'] == 'Confirmed' and data['quantity_unit'] == data['price_unit'] == 'piece'
        and data['currency'] in ('PKR','USD','EUR','GBP','AED')
    ):
        payload.update(quantity=int(Decimal(str(data['quantity']))), confirmed=observed, price=str(data['price']), currency=data['currency'])
    elif {'availability', 'quantity', 'quantity_unit', 'price', 'price_unit', 'currency'} & set(fields):
        payload.pop('confirmed', None)
    if 'valid_until' in fields:
        payload['valid_until'] = data['valid_until']
    store(conn, record['vendor_id'], 'stock', record['natural_key'], record['parent_id'], payload, actor)


CONTROLLED_TEST_PREFIX = '[TEST]'  # controlled QA records in the live database; same rule as frontend/lib/trade/dashboard.ts


def controlled_test_vendors(conn):
    return {row[0] for row in conn.execute("SELECT id FROM vendors WHERE substr(name,1,6)=?", (CONTROLLED_TEST_PREFIX,))}


@router.get('/admin/summary')
def summary(actor=Depends(admin)):
    """Genuine operational counts. Controlled [TEST] suppliers still flow through every workflow, but are counted
    separately under 'controlled_test' and never in the genuine totals."""
    with connection() as conn:
        ready(conn)
        test = controlled_test_vendors(conn)
        all_stock = eligible_stock(conn)
        stock = [row for row in all_stock if row['vendor_id'] not in test]
        all_records = conn.execute(RECORDS + " WHERE r.kind IN ('company','product','stock','catalog','document')").fetchall()
        records = [row for row in all_records if row['vendor_id'] not in test]

        def vendors_of(sql):
            return [row[0] for row in conn.execute(sql)]
        registered = vendors_of('SELECT vendor_id FROM supplier_profiles WHERE email_verified_at IS NOT NULL')
        sent = vendors_of("SELECT vendor_id FROM supplier_access_tokens WHERE purpose='invite' AND status IN ('Sent','Delivered')")
        accepted = vendors_of("SELECT vendor_id FROM supplier_access_tokens WHERE purpose='invite' AND consumed_at IS NOT NULL")
        genuine = lambda ids: sum(v not in test for v in ids)
        return {
            'registered': genuine(registered),
            'verified_suppliers': sum(row['kind'] == 'company' and row['decision'] == 'Approved' for row in records),
            'approved_products': sum(row['kind'] == 'product' and row['decision'] == 'Approved' for row in records),
            'pending_approvals': sum(row['decision'] is None for row in records),
            'invitations_sent': genuine(sent),
            'invitations_accepted': genuine(accepted),
            'available_lots': len(stock), 'available_pieces': sum(row['quantity'] for row in stock),
            'dimensional_cbm': sum(row['dimensional_cbm'] for row in stock),
            'stock_revalidation': sum(row['kind'] == 'stock' and row['decision'] == 'Approved' for row in records) - len(stock),
            'pending_company': sum(row['kind'] == 'company' and row['decision'] is None for row in records),
            'controlled_test': {
                'suppliers': len(test), 'registered': len(registered) - genuine(registered),
                'invitations_sent': len(sent) - genuine(sent), 'records': len(all_records) - len(records),
                'available_lots': len(all_stock) - len(stock),
            },
        }


from . import workspace  # noqa: E402,F401  (admin workspace endpoints share this router)
