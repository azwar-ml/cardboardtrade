"""Admin workspace endpoints for the supplier pages (added 2026-12-01).

Invitations, the verification queue, evidence detail, verified inventory, the supplier directory and supplier profile.
They share the portal router and the same append-only data. Nothing here verifies a supplier by itself:
decisions still go through `POST /admin/vendors/{id}/review`, which keeps the Operations policy checks.
"""
import csv
import datetime as dt
import io
import json
import re
from typing import Literal, Optional
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .api import admin, supplier_cost_reader, supplier_reviewer
from .onboarding import identity
from .portal import (LinkSupplier, RECORDS, invite_blockers, audit, decoded, eligible_stock, email_mode, history_rows, limit, link_supplier,
                     onboarding_verified, ready, reviewer_record, REVIEW_KINDS, router, send_access, supplier_review_scope)
from .storage import connection, now

KINDS = ('company', 'document', 'product', 'catalog', 'stock')
DECISION_STATUS = {None: 'pending', 'Approved': 'approved', 'Rejected': 'rejected', 'Changes requested': 'changes_requested'}
FRESH_DAYS = 7


def has_table(conn, name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone())


def parse(value):
    """Read an ISO time or a plain date as an aware UTC time; None when it cannot be read."""
    try:
        moment = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')) if value else None
    except ValueError:
        return None
    return moment if moment is None or moment.tzinfo else moment.replace(tzinfo=dt.timezone.utc)


def days_since(value):
    moment = parse(value)
    return max(0, (dt.datetime.now(dt.timezone.utc) - moment).days) if moment else None


def days_until(day):
    try:
        return (dt.date.fromisoformat(day[:10]) - dt.datetime.now(dt.timezone.utc).date()).days
    except (TypeError, ValueError):
        return None


def reviewers(conn):
    return [dict(row) for row in conn.execute("SELECT id,name FROM users WHERE role IN ('admin','supplier_manager') AND active=1 ORDER BY name")]


# ---------------------------------------------------------------- invitations

STAGE = """CASE WHEN t.consumed_at IS NOT NULL THEN 'accepted' WHEN t.revoked_at IS NOT NULL THEN 'revoked'
  WHEN t.expires_at<=:now THEN 'expired' WHEN t.status IN ('Queued','Link created') THEN 'pending'
  WHEN t.status IN ('Sent','Test accepted') THEN 'sent' WHEN t.status='Delivered' THEN 'delivered'
  WHEN t.status IN ('Failed','Uncertain','Bounced','Complained','Delivery Failed') THEN 'failed'
  WHEN t.status='Delivery Delayed' THEN 'delayed' ELSE lower(t.status) END"""
STAGES = ['pending', 'sent', 'delivered', 'delayed', 'failed', 'accepted', 'expired', 'revoked']


@router.get('/admin/invitations')
def invitations(page: int = Query(1, ge=1, le=100000), q: str = Query('', max_length=160),
                state: str = Query('', max_length=20), actor=Depends(admin)):
    if state and state not in STAGES:
        raise HTTPException(422, 'Unknown invitation state')
    with connection() as conn:
        ready(conn)
        base = f"""FROM supplier_access_tokens t JOIN vendors v ON v.id=t.vendor_id WHERE t.purpose='invite'
                   AND (instr(lower(v.name),lower(:q))>0 OR instr(lower(t.email),lower(:q))>0)"""
        args = {'now': now(), 'q': q.strip(), 'state': state, 'offset': (page - 1) * 25}
        rows = conn.execute(f"""
          SELECT * FROM (SELECT t.id,t.vendor_id,t.email,t.provider_id,t.created_at,t.expires_at,t.consumed_at,t.revoked_at,
            t.status raw_status,v.name supplier,{STAGE} state {base})
          WHERE (:state='' OR state=:state) ORDER BY created_at DESC,id LIMIT 26 OFFSET :offset
        """, args).fetchall()
        counts = {r['state']: r['n'] for r in conn.execute(f"SELECT {STAGE} state,count(*) n FROM supplier_access_tokens t WHERE t.purpose='invite' GROUP BY 1", {'now': now()})}
    items = []
    for row in rows[:25]:
        item = dict(row)
        provider = item['provider_id'] or ''
        if item['raw_status'] == 'Link created':
            item['channel'] = 'manual link'
        else:
            item['channel'] = 'mock outbox' if provider.startswith('mock-') else 'test' if provider.startswith('test-') else 'provider' if provider else 'none'
        items.append(item)
    return {'items': items, 'more': len(rows) > 25, 'page_size': 25, 'counts': counts, 'states': STAGES,
            'total': sum(counts.values()), 'mode': email_mode() or 'disabled'}


@router.get('/admin/invitations/eligible')
def eligible_invitations(actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        active = {r['vendor_id'] for r in conn.execute("""
          SELECT vendor_id FROM supplier_access_tokens WHERE purpose='invite' AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>?
        """, (now(),))}
        registered = {r['vendor_id'] for r in conn.execute('SELECT vendor_id FROM supplier_profiles WHERE password_hash IS NOT NULL')}
        suspended = {r['vendor_id'] for r in conn.execute('SELECT vendor_id FROM supplier_profiles WHERE suspended=1')}

        def blocker(vendor_id):
            if vendor_id in registered:
                return 'Account already activated'
            if vendor_id in suspended:
                return 'Account suspended'
            if vendor_id in active:
                return 'An invitation is already active. Resend or revoke it from the Invitations list.'
            return None

        items, linked = [], set()
        for row in conn.execute("""
          SELECT a.id,a.company,a.email,a.status,a.created_at,l.vendor_id FROM supplier_applications a
          LEFT JOIN supplier_application_links l ON l.application_id=a.id WHERE a.status='Approved' ORDER BY a.created_at DESC LIMIT 100
        """):
            if row['vendor_id']:
                linked.add(row['vendor_id'])
            items.append({'kind': 'application', 'application_id': row['id'], 'vendor_id': row['vendor_id'], 'company': row['company'],
                          'email': row['email'], 'basis': 'Approved application', 'since': row['created_at'],
                          'blocker': (blocker(row['vendor_id']) or next(iter(invite_blockers(conn, row['vendor_id'])), None)) if row['vendor_id'] else None})
        for row in conn.execute("""
          SELECT id,name,email,status,created_at FROM vendors WHERE status!='blocked' AND COALESCE(email,'')!='' ORDER BY name
        """):
            if row['id'] in linked or row['id'] in registered:
                continue
            if row['status'] != 'active':
                continue  # OQ-054: only admin-approved suppliers
            items.append({'kind': 'vendor', 'application_id': None, 'vendor_id': row['id'], 'company': row['name'], 'email': row['email'],
                          'basis': 'Active supplier', 'since': row['created_at'],
                          'blocker': blocker(row['id']) or next(iter(invite_blockers(conn, row['id'])), None)})
    return {'items': items}


class Target(BaseModel):
    application_id: Optional[str] = Field(default=None, max_length=40)
    vendor_id: Optional[int] = Field(default=None, gt=0)
    email: str = Field(default='', max_length=254)


def resolve(conn, body):
    """Find the company, recipient and any blockers for an invitation without writing anything."""
    blockers = []
    company = email = ''
    vendor_id = body.vendor_id
    if body.application_id:
        app = conn.execute('SELECT company,email,status FROM supplier_applications WHERE id=?', (body.application_id,)).fetchone()
        if not app:
            raise HTTPException(404, 'Application not found')
        company, email = app['company'], app['email']
        if app['status'] != 'Approved':
            blockers.append('The application must be approved before an invitation can be sent.')
        link = conn.execute('SELECT vendor_id FROM supplier_application_links WHERE application_id=?', (body.application_id,)).fetchone()
        vendor_id = vendor_id or (link[0] if link else None)
    if vendor_id:
        vendor = conn.execute('SELECT name,email,status FROM vendors WHERE id=?', (vendor_id,)).fetchone()
        if not vendor:
            raise HTTPException(404, 'Supplier not found')
        company = company or vendor['name']
        email = body.email.strip() or email or vendor['email'] or ''
        if vendor['status'] == 'blocked':
            blockers.append('This supplier is blocked.')
        else:
            blockers += [b for b in invite_blockers(conn, vendor_id) if b not in blockers]
        profile = conn.execute('SELECT password_hash,suspended,email FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone()
        if profile and profile['password_hash']:
            blockers.append('This account is already activated. Use password reset instead.')
        if profile and profile['suspended']:
            blockers.append('This account is suspended.')
        if profile:
            email = profile['email']
            if body.email.strip() and body.email.strip().lower() != (email or '').lower():
                blockers.append('This supplier account already has an email address. Change it on the supplier profile first.')
    elif not body.application_id:
        raise HTTPException(422, 'Choose an approved application or a supplier')
    email = (body.email.strip() or email).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        blockers.append('A valid recipient email is needed.')
    return company, email, vendor_id, blockers


@router.post('/admin/invitations/preview')
def preview_invitation(body: Target, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        company, email, vendor_id, blockers = resolve(conn, body)
        active = conn.execute("""
          SELECT id,status,created_at,expires_at FROM supplier_access_tokens WHERE vendor_id=? AND purpose='invite'
          AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>? ORDER BY created_at DESC LIMIT 1
        """, (vendor_id, now())).fetchone() if vendor_id else None
    days = int(__import__('os').getenv('SUPPLIER_INVITE_DAYS', '7') or 7)
    days = min(30, max(1, days))
    return {'company': company, 'recipient': email, 'vendor_id': vendor_id, 'subject': 'Activate your supplier account',
            'body': f'Cardboard Package\n\nActivate your supplier account\n[A single-use secure activation link is created when you send. It expires after {days} days.]',
            'expires_days': days, 'will_open_account': vendor_id is None or not conn_has_profile(vendor_id),
            'mode': email_mode() or 'disabled', 'blockers': blockers, 'active_invitation': dict(active) if active else None}


def conn_has_profile(vendor_id):
    with connection() as conn:
        return bool(conn.execute('SELECT 1 FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone())


class CreateInvitation(Target):
    resend: bool = True
    authorization: str = Field(default='', max_length=20)


@router.post('/admin/invitations')
def create_invitation(body: CreateInvitation, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        company, email, vendor_id, blockers = resolve(conn, body)
    if blockers:
        raise HTTPException(409, blockers[0])
    # Rate limit before any write (security review 2026-12-01). Key on the supplier, or on the application when new.
    limit('invite', str(vendor_id or f'application:{body.application_id}'), 5, 3600)
    vendor_id = link_supplier(LinkSupplier(vendor_id=vendor_id, application_id=body.application_id, email=email, company=company), actor)['vendor_id']
    result = send_access(vendor_id, 'invite', actor['id'], body.authorization, body.resend)
    return {'vendor_id': vendor_id, **result}


@router.get('/admin/invitations/{identifier}')
def invitation_detail(identifier: str, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        row = conn.execute(f"""
          SELECT t.id,t.vendor_id,t.email,t.provider_id,t.created_at,t.expires_at,t.consumed_at,t.revoked_at,t.status raw_status,
                 v.name supplier,{STAGE} state
          FROM supplier_access_tokens t JOIN vendors v ON v.id=t.vendor_id WHERE t.id=:id AND t.purpose='invite'
        """, {'id': identifier, 'now': now()}).fetchone()
        if not row:
            raise HTTPException(404, 'Invitation not found')
        events = conn.execute("""
          SELECT p.action,p.detail,p.created_at,u.name actor_name FROM supplier_portal_audit p LEFT JOIN users u ON u.id=p.actor_id
          WHERE p.vendor_id=? AND (p.detail=? OR p.detail LIKE ?) ORDER BY p.id DESC
        """, (row['vendor_id'], identifier, identifier + ' %')).fetchall()
        others = conn.execute(f"""SELECT t.id,t.created_at,{STAGE} state FROM supplier_access_tokens t WHERE t.vendor_id=:v AND t.purpose='invite'
                                  AND t.id!=:id ORDER BY t.created_at DESC LIMIT 20""", {'v': row['vendor_id'], 'id': identifier, 'now': now()}).fetchall()
    return {'invitation': dict(row), 'events': [dict(e) for e in events], 'others': [dict(o) for o in others], 'mode': email_mode() or 'disabled'}


# ---------------------------------------------------------------- verification

def assignments(conn):
    if not has_table(conn, 'supplier_review_assignments'):
        return None
    return {r['record_id']: dict(r) for r in conn.execute("""
      SELECT a.record_id,a.user_id,u.name assigned_name,a.assigned_at FROM supplier_review_assignments a LEFT JOIN users u ON u.id=a.user_id""")}


def label(record):
    return record['payload'].get('title') or record['kind']


@router.get('/admin/verification')
def verification(kind: Optional[Literal['company', 'document', 'product', 'stock', 'catalog']] = None,
                 status: Literal['open', 'pending', 'changes_requested', 'approved', 'rejected', 'all'] = 'open',
                 q: str = Query('', max_length=160), assigned: str = Query('', max_length=12),
                 page: int = Query(1, ge=1, le=100000), actor=Depends(supplier_reviewer)):
    with connection() as conn:
        ready(conn)
        scope, args = supplier_review_scope(conn, actor)
        rows = conn.execute("WITH records AS (" + RECORDS + f""")
          SELECT r.*,vendors.name supplier FROM records r JOIN vendors ON vendors.id=r.vendor_id
          WHERE r.kind!='message' AND {scope} ORDER BY revision_id DESC""", args).fetchall()
        assigned_map = assignments(conn)
        people = reviewers(conn)
    needle = q.strip().casefold()
    pool = []
    for row in rows:
        if actor['role'] != 'admin' and row['kind'] not in REVIEW_KINDS:
            continue
        item = reviewer_record(decoded(row), row['kind'], actor)
        item['status'] = DECISION_STATUS.get(row['decision'], 'pending')
        item['title'] = label(item)
        item['age_days'] = days_since(row['created_at'])
        mine = (assigned_map or {}).get(row['id'])
        item['assigned_to'] = mine['user_id'] if mine else None
        item['assigned_name'] = mine['assigned_name'] if mine else None
        if needle and needle not in (item['title'] + ' ' + row['supplier']).casefold():
            continue
        if assigned == 'none' and item['assigned_to']:
            continue
        if assigned.isdigit() and item['assigned_to'] != int(assigned):
            continue
        pool.append(item)
    by_status = {key: sum(item['status'] == key for item in pool) for key in ('pending', 'changes_requested', 'approved', 'rejected')}
    wanted = {'open': ('pending', 'changes_requested'), 'all': tuple(by_status)}.get(status, (status,))
    in_status = [item for item in pool if item['status'] in wanted]
    by_kind = {k: sum(item['kind'] == k for item in in_status) for k in KINDS}
    shown = [item for item in in_status if kind is None or item['kind'] == kind]
    for item in shown:  # the list needs short facts, not whole payloads
        payload = item['payload']
        item['facts'] = {key: payload[key] for key in ('quantity', 'price', 'currency', 'file_kind', 'scan_status', 'category', 'registration', 'city') if payload.get(key) not in (None, '')}
        del item['payload']
    offset = (page - 1) * 25
    return {'items': shown[offset:offset + 25], 'more': len(shown) > offset + 25, 'total': len(shown), 'page_size': 25,
            'by_kind': by_kind, 'by_status': by_status, 'reviewers': people, 'assignments_enabled': assigned_map is not None}


class Assign(BaseModel):
    user_id: Optional[int] = None


@router.post('/admin/records/{record_id}/assign')
def assign_record(record_id: int, body: Assign, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        if not has_table(conn, 'supplier_review_assignments'):
            raise HTTPException(503, 'Supplier workspace migration is required (run agents.supplier_discovery.portal_migration)')
        conn.execute('BEGIN IMMEDIATE')
        record = conn.execute('SELECT vendor_id,kind FROM supplier_portal_records WHERE id=?', (record_id,)).fetchone()
        if not record:
            raise HTTPException(404, 'Record not found')
        if body.user_id is None:
            conn.execute('DELETE FROM supplier_review_assignments WHERE record_id=?', (record_id,))
            audit(conn, record['vendor_id'], actor['id'], 'Reviewer removed', f'record {record_id}')
            return {'ok': True}
        person = conn.execute("SELECT name,role FROM users WHERE id=? AND role IN ('admin','supplier_manager') AND active=1", (body.user_id,)).fetchone()
        if not person or (person['role'] == 'supplier_manager' and record['kind'] not in REVIEW_KINDS):
            raise HTTPException(422, 'Choose an active reviewer authorized for this record')
        conn.execute("""INSERT INTO supplier_review_assignments(record_id,user_id,assigned_by,assigned_at) VALUES(?,?,?,?)
                        ON CONFLICT(record_id) DO UPDATE SET user_id=excluded.user_id,assigned_by=excluded.assigned_by,assigned_at=excluded.assigned_at""",
                     (record_id, body.user_id, actor['id'], now()))
        audit(conn, record['vendor_id'], actor['id'], 'Reviewer assigned', f'record {record_id} to {person["name"]}')
    return {'ok': True}


def stock_checks(conn, record, payload):
    """Plain-language reasons a stock lot is or is not verified virtual inventory right now."""
    vendor_id = record['vendor_id']
    company = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='company'", (vendor_id,)).fetchone()
    product = conn.execute(RECORDS + ' WHERE r.id=?', (record['parent_id'],)).fetchone() if record['parent_id'] else None
    docs = conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind='document'", (vendor_id,)).fetchall()
    review = conn.execute('SELECT company_revision_id,product_revision_id FROM supplier_portal_reviews WHERE id=?', (record['review_id'],)).fetchone() if record['review_id'] else None
    profile = conn.execute("""SELECT p.email_verified_at,p.suspended,v.status FROM supplier_profiles p JOIN vendors v ON v.id=p.vendor_id WHERE p.vendor_id=?""", (vendor_id,)).fetchone()
    confirmed_age = days_since(payload.get('confirmed'))
    valid_left = days_until(payload.get('valid_until'))
    try:
        positive_price = float(payload.get('price') or 0) > 0
    except ValueError:
        positive_price = False
    return [
        ('Company profile approved', bool(company and company['decision'] == 'Approved')),
        ('At least one business document approved', any(d['decision'] == 'Approved' for d in docs)),
        ('Current onboarding checklist approved', onboarding_verified(conn, vendor_id)),
        ('Product approved', bool(product and product['decision'] == 'Approved')),
        ('This stock revision approved', record['decision'] == 'Approved'),
        ('Approval still matches the current company and product revisions',
         bool(review and company and product and review['company_revision_id'] == company['revision_id'] and review['product_revision_id'] == product['revision_id'])),
        ('Supplier account active', bool(profile and profile['email_verified_at'] and not profile['suspended'] and profile['status'] != 'blocked')),
        ('Supplier activated by an admin (status active)', bool(profile and profile['status'] == 'active')),
        ('Ready stock', payload.get('availability') == 'Ready stock'),
        ('Quantity above zero', (payload.get('quantity') or 0) > 0),
        ('Unit price above zero', positive_price),
        (f'Price valid through today or later (valid until {payload.get("valid_until", "not set")})', valid_left is not None and valid_left >= 0),
        (f'Confirmed within the last {FRESH_DAYS} days (confirmed {payload.get("confirmed", "not set")})', confirmed_age is not None and confirmed_age <= FRESH_DAYS - 1),
    ]


@router.get('/admin/records/{record_id}')
def record_detail(record_id: int, actor=Depends(supplier_reviewer)):
    from .portal import RECORDS as base
    with connection() as conn:
        ready(conn)
        scope, args = supplier_review_scope(conn, actor)
        row = conn.execute(base + f' WHERE r.id=? AND {scope}', (record_id, *args)).fetchone()
        if not row:
            raise HTTPException(404, 'Record not found')
        raw = decoded(row)
        record = reviewer_record(raw, row['kind'], actor)
        vendor = conn.execute('SELECT id,name,email,status FROM vendors WHERE id=?', (row['vendor_id'],)).fetchone()
        reviews = conn.execute("""
          SELECT r.id,r.revision_id,r.decision,r.reason,r.created_at,u.name actor_name FROM supplier_portal_reviews r
          JOIN supplier_portal_revisions v ON v.id=r.revision_id LEFT JOIN users u ON u.id=r.actor_id
          WHERE v.record_id=? ORDER BY r.id DESC
        """, (record_id,)).fetchall()
        mine = (assignments(conn) or {}).get(record_id)
        company = conn.execute(base + f" WHERE r.vendor_id=? AND r.kind='company' AND {scope}", (row['vendor_id'], *args)).fetchone()
        parent = conn.execute(base + f' WHERE r.id=? AND {scope}', (row['parent_id'], *args)).fetchone() if row['parent_id'] else None
        checks = stock_checks(conn, row, raw['payload']) if row['kind'] == 'stock' else None
        verified = bool(checks) and any(lot['id'] == record_id for lot in eligible_stock(conn))
        events = conn.execute("""
          SELECT p.action,p.detail,p.created_at,u.name actor_name FROM supplier_portal_audit p LEFT JOIN users u ON u.id=p.actor_id
          WHERE p.vendor_id=? ORDER BY p.id DESC LIMIT 30""", (row['vendor_id'],)).fetchall()
        qualification = None
        if actor['role'] == 'admin' and has_table(conn, 'qualification_jobs'):
            qualification = conn.execute("""SELECT j.status,j.review_status,j.report FROM qualification_jobs j JOIN discovery_leads l ON l.id=j.lead_id
                                            WHERE l.linked_vendor_id=? AND j.kind='verification' ORDER BY j.id DESC LIMIT 1""", (row['vendor_id'],)).fetchone()
        preview = None
        payload = record['payload']
        if payload.get('sha256') and payload.get('file_kind') == 'csv':
            content = conn.execute('SELECT content FROM supplier_portal_files WHERE digest=?', (payload['sha256'],)).fetchone()
            if content:
                text = content['content'][:20000].decode('utf-8', 'replace')
                preview = [line[:12] for line in list(csv.reader(io.StringIO(text)))[:12]]
        docs = [decoded(d) for d in conn.execute(
            base + f" WHERE r.vendor_id=? AND r.kind='document' AND {scope} ORDER BY r.id DESC",
            (row['vendor_id'], *args))]
        def titled(item):
            item = reviewer_record(item, item['kind'], actor)
            return {**item, 'title': label(item), 'status': DECISION_STATUS.get(item['decision'], 'pending')}
        related = {'company': titled(decoded(company)) if company and company['id'] != record_id else None,
                   'parent': titled(decoded(parent)) if parent else None, 'documents': [titled(d) for d in docs]}
        revisions = [reviewer_record(item, row['kind'], actor) for item in history_rows(conn, record_id)]
    return {'record': {**record, 'status': DECISION_STATUS.get(row['decision'], 'pending'), 'title': label(record)},
            'vendor': dict(vendor), 'reviews': [dict(r) for r in reviews], 'revisions': revisions,
            'assignment': mine, 'reviewers': reviewers_list(), 'related': related, 'checks': [{'label': a, 'ok': b} for a, b in checks] if checks else None,
            'verified': verified, 'activity': [dict(e) for e in events] if actor['role'] == 'admin' else [], 'preview': preview,
            'advisory': dict(qualification) if qualification else None}


def reviewers_list():
    with connection() as conn:
        return reviewers(conn)


# ---------------------------------------------------------------- verified inventory

BUILD = re.compile(r'\b([KTSWM]\d{2,3}(?:\s*/\s*[KTSWM]?\d{2,3}){1,4})\b', re.I)
SIZE = re.compile(r'(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(mm|cm|in|inch|inches)?', re.I)
MM = {'mm': 1, 'cm': 10, 'in': 25.4, 'inch': 25.4, 'inches': 25.4}


def parse_text_spec(text):
    """Fallback for old products that only have free text. Reads GSM, ply, board build, flute and size when written plainly."""
    found = {}
    if m := re.search(r'(\d{2,4})\s*gsm', text, re.I):
        found['gsm'] = int(m[1])
    if m := re.search(r'\b([357])\s*[- ]?ply', text, re.I):
        found['ply'] = int(m[1])
    if m := BUILD.search(text):
        found['board_build'] = re.sub(r'\s+', '', m[1]).upper()
    if m := re.search(r'\b([A-F]{1,2})[- ]flute|flute\s*[:=-]?\s*([A-F]{1,2})\b', text, re.I):
        found['flute'] = (m[1] or m[2]).upper()
    if m := SIZE.search(text):
        factor = MM[(m[4] or 'mm').lower()]
        dims = [round(float(m[i]) * factor) for i in (1, 2, 3)]
        if all(1 <= d <= 10000 for d in dims):
            found['length_mm'], found['width_mm'], found['height_mm'] = dims
    return found


def enrich(lot):
    age = days_since(lot.get('confirmed'))
    left = days_until(lot.get('valid_until'))
    lot['confirmed_age_days'] = age
    lot['price_days_left'] = left
    lot['freshness'] = 'expiring' if left is not None and left <= 14 else 'fresh' if age is not None and age <= 2 else 'aging'
    info = lot.get('product_info') or {}
    # Structured values win. Only fields that are blank are read from the old free text (title and details).
    text = ' '.join(str(info.get(key) or '') for key in ('title', 'details')) + ' ' + str(lot.get('product') or '')
    spec = parse_text_spec(text)
    pick = lambda key: info.get(key) if info.get(key) not in (None, '') else spec.get(key)
    lot['category'] = info.get('category') or ''
    lot['material'] = info.get('material') or ''
    lot['gsm'], lot['ply'] = pick('gsm'), pick('ply')
    lot['board_build'], lot['flute'] = pick('board_build') or '', pick('flute') or ''
    lot['spec_source'] = 'structured' if any(info.get(k) not in (None, '') for k in ('gsm', 'ply', 'board_build', 'flute')) else ('text' if spec else 'none')
    # Units, weight and volume. Old lots have no unit, which means pieces.
    unit = lot.get('unit') or 'pieces'
    lot['unit'] = unit
    quantity = lot.get('quantity') or 0
    weight = lot.get('weight_kg')
    if weight:
        per = 1000 if lot.get('weight_basis') == 'per_1000' else 1
        lot['weight_kg_per_unit'] = weight / per
        lot['total_weight_kg'] = {'tonnes': quantity * 1000.0, 'kg': float(quantity)}.get(unit, quantity * weight / per)
    elif unit in ('kg', 'tonnes'):
        lot['total_weight_kg'] = quantity * (1000.0 if unit == 'tonnes' else 1.0)
    if lot.get('cbm_per_1000') and unit == 'pieces':
        lot['dimensional_cbm'] = quantity / 1000 * lot['cbm_per_1000']
        lot['volume_basis'] = 'supplier CBM per 1000'
    elif unit == 'pieces':
        dims = [lot.get(k) or info.get(k) for k in ('length_mm', 'width_mm', 'height_mm')]
        lot['volume_basis'] = 'carton dimensions' if all(dims) else 'not available'
        if all(dims):
            lot['dimensional_cbm'] = dims[0] * dims[1] * dims[2] * quantity / 1_000_000_000
    else:
        # Dimensions describe one piece, so they cannot give a volume for kg, tonnes or bundles.
        lot['dimensional_cbm'] = 0.0
        lot['volume_basis'] = 'not available for ' + unit
    return lot


@router.get('/admin/inventory')
def inventory(q: str = Query('', max_length=160), page: int = Query(1, ge=1, le=100000),
              vendor_id: Optional[int] = Query(None, gt=0), currency: Optional[Literal['PKR', 'USD', 'EUR', 'GBP', 'AED']] = None,
              min_qty: Optional[int] = Query(None, ge=0), max_moq: Optional[int] = Query(None, ge=1),
              category: str = Query('', max_length=120), freshness: Literal['', 'fresh', 'aging', 'expiring'] = '',
              sort: Literal['confirmed', 'quantity', 'price', 'supplier'] = 'confirmed', actor=Depends(supplier_cost_reader)):
    with connection() as conn:
        ready(conn)
        lots = [enrich(lot) for lot in eligible_stock(conn)]
        approved = conn.execute("WITH records AS (" + RECORDS + ") SELECT count(*) FROM records WHERE kind='stock' AND decision='Approved'").fetchone()[0]
        pending = conn.execute("WITH records AS (" + RECORDS + ") SELECT count(*) FROM records WHERE kind='stock' AND decision IS NULL").fetchone()[0]
    suppliers = sorted({(lot['vendor_id'], lot['supplier']) for lot in lots}, key=lambda pair: pair[1].casefold())
    categories = sorted({lot['category'] for lot in lots if lot['category']}, key=str.casefold)
    needle, wanted = q.strip().casefold(), category.strip().casefold()
    rows = [lot for lot in lots
            if needle in (lot['product'] + ' ' + lot['supplier'] + ' ' + lot['warehouse']).casefold()
            and (not wanted or wanted in (lot['category'] + ' ' + lot['material']).casefold())
            and (vendor_id is None or lot['vendor_id'] == vendor_id) and (currency is None or lot['currency'] == currency)
            and (min_qty is None or lot['quantity'] >= min_qty) and (max_moq is None or lot['moq'] <= max_moq)
            and (not freshness or lot['freshness'] == freshness)]
    key = {'confirmed': lambda l: (l['confirmed'], l['id']), 'quantity': lambda l: (l['quantity'], l['id']),
           'price': lambda l: (float(l['price']), l['id']), 'supplier': lambda l: (l['supplier'].casefold(), l['id'])}[sort]
    rows.sort(key=key, reverse=sort in ('confirmed', 'quantity'))
    offset = (page - 1) * 25
    return {'items': rows[offset:offset + 25], 'total': len(rows), 'page_size': 25,
            'summary': {'lots': len(lots), 'pieces': sum(l['quantity'] for l in lots if l['unit'] == 'pieces'), 'suppliers': len(suppliers),
                        'expiring': sum(l['freshness'] == 'expiring' for l in lots), 'cbm': round(sum(l['dimensional_cbm'] for l in lots), 2),
                        'approved_not_current': max(0, approved - len(lots)), 'awaiting_review': pending},
            'suppliers': [{'id': a, 'name': b} for a, b in suppliers], 'categories': categories}


# ---------------------------------------------------------------- supplier directory and profile

def host_of(site):
    try:
        site = site or ''
        return (urlsplit(site if '://' in site else 'https://' + site).hostname or '').removeprefix('www.') if site else ''
    except ValueError:
        return ''


def supplier_facts(conn):
    """One pass over the portal data: everything the directory and the profile need to describe each supplier."""
    facts = {}
    for row in conn.execute('SELECT id,am_user_id FROM vendors'):
        facts[row['id']] = {'source': 'manual', 'portal': 'none', 'verification': 'not_submitted', 'products': 0, 'approved_products': 0,
                            'catalog_products': 0, 'verified_lots': 0, 'last_confirmed': None, 'pending': 0}
    for row in conn.execute('SELECT discovery_leads.linked_vendor_id v FROM discovery_leads WHERE linked_vendor_id IS NOT NULL'):
        if row['v'] in facts:
            facts[row['v']]['source'] = 'discovery'
    if has_table(conn, 'supplier_application_links'):
        for row in conn.execute('SELECT vendor_id FROM supplier_application_links'):
            if row['vendor_id'] in facts:
                facts[row['vendor_id']]['source'] = 'application'
    open_invites = {r['vendor_id'] for r in conn.execute("""SELECT vendor_id FROM supplier_access_tokens WHERE purpose='invite'
                    AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>?""", (now(),))}
    for row in conn.execute('SELECT vendor_id,password_hash,email_verified_at,suspended FROM supplier_profiles'):
        if row['vendor_id'] in facts:
            facts[row['vendor_id']]['portal'] = ('suspended' if row['suspended'] else 'active' if row['email_verified_at'] else
                                                  'invited' if row['vendor_id'] in open_invites else 'account_opened')
    previous_approvals = []
    for row in conn.execute(RECORDS + " WHERE r.kind!='message'"):
        fact = facts.get(row['vendor_id'])
        if not fact:
            continue
        if row['decision'] is None or row['decision'] == 'Changes requested':
            fact['pending'] += 1
        if row['kind'] == 'company':
            fact['verification'] = {None: 'pending', 'Approved': 'verified', 'Rejected': 'rejected', 'Changes requested': 'changes_requested'}[row['decision']]
            if row['decision'] == 'Approved':
                previous_approvals.append(row['vendor_id'])
        elif row['kind'] == 'product':
            fact['products'] += 1
            fact['approved_products'] += row['decision'] == 'Approved'
        elif row['kind'] == 'stock':
            confirmed = json.loads(row['payload']).get('confirmed')
            if confirmed and (not fact['last_confirmed'] or confirmed > fact['last_confirmed']):
                fact['last_confirmed'] = confirmed
    for vendor_id in previous_approvals:
        if not onboarding_verified(conn, vendor_id):
            facts[vendor_id]['verification'] = 'pending'
    for lot in eligible_stock(conn):
        if lot['vendor_id'] in facts:
            facts[lot['vendor_id']]['verified_lots'] += 1
    if has_table(conn, 'catalog_products'):
        for row in conn.execute("SELECT vendor_id,count(*) n FROM catalog_products WHERE json_extract(source,'$.demo')=0 GROUP BY vendor_id"):
            if row['vendor_id'] in facts:
                facts[row['vendor_id']]['catalog_products'] = row['n']
    return facts


@router.get('/admin/directory')
def directory(q: str = Query('', max_length=160), status: str = Query('', max_length=20), source: Literal['', 'manual', 'discovery', 'application'] = '',
              portal: str = Query('', max_length=20), verification: str = Query('', max_length=24),
              sort: Literal['name', 'recent', 'status', 'lots', 'confirmed'] = 'name', page: int = Query(1, ge=1, le=100000), actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        facts = supplier_facts(conn)
        vendors = conn.execute("""SELECT v.id,v.code,v.name,v.city,v.business_type,v.product_lines,v.status,v.email,v.created_at,v.website,u.name am_name
                                  FROM vendors v LEFT JOIN users u ON u.id=v.am_user_id""").fetchall()
        keys = {}
        for v in vendors:
            for key in {'e:' + (v['email'] or '').strip().casefold(), 'n:' + identity(v['name'] or ''), 'w:' + host_of(v['website'])}:
                if key[2:]:
                    keys.setdefault(key, []).append(v['id'])
    needle = q.strip().casefold()
    rows = []
    for v in vendors:
        item = {**dict(v), **facts[v['id']]}
        item['product_lines'] = json.loads(v['product_lines'] or '[]') if (v['product_lines'] or '').startswith('[') else []
        item['duplicates'] = sorted({o for key in ({'e:' + (v['email'] or '').strip().casefold(), 'n:' + identity(v['name'] or ''), 'w:' + host_of(v['website'])})
                                     if key[2:] for o in keys.get(key, []) if o != v['id']})
        rows.append(item)
    summary = {'total': len(rows), 'verified': sum(r['verification'] == 'verified' for r in rows),
               'portal_active': sum(r['portal'] == 'active' for r in rows), 'with_verified_stock': sum(r['verified_lots'] > 0 for r in rows),
               'awaiting_review': sum(r['pending'] > 0 for r in rows), 'possible_duplicates': sum(bool(r['duplicates']) for r in rows)}
    rows = [r for r in rows
            if (not needle or needle in (r['name'] + ' ' + (r['city'] or '') + ' ' + (r['email'] or '') + ' ' + ' '.join(r['product_lines'])).casefold())
            and (not status or r['status'] == status) and (not source or r['source'] == source)
            and (not portal or r['portal'] == portal) and (not verification or r['verification'] == verification)]
    rows.sort(key=lambda r: r['name'].casefold())
    if sort == 'recent':
        rows.sort(key=lambda r: r['created_at'] or '', reverse=True)
    elif sort == 'status':
        rows.sort(key=lambda r: r['status'])
    elif sort == 'lots':
        rows.sort(key=lambda r: r['verified_lots'], reverse=True)
    elif sort == 'confirmed':
        rows.sort(key=lambda r: r['last_confirmed'] or '', reverse=True)
    offset = (page - 1) * 25
    return {'items': rows[offset:offset + 25], 'total': len(rows), 'page_size': 25, 'summary': summary}


@router.get('/admin/vendors/{vendor_id}/profile')
def supplier_profile(vendor_id: int, actor=Depends(admin)):
    with connection() as conn:
        ready(conn)
        vendor = conn.execute('SELECT v.*,u.name am_name FROM vendors v LEFT JOIN users u ON u.id=v.am_user_id WHERE v.id=?', (vendor_id,)).fetchone()
        if not vendor:
            raise HTTPException(404, 'Supplier not found')
        fact = supplier_facts(conn)[vendor_id]
        profile = conn.execute('SELECT email,email_verified_at,suspended,created_at FROM supplier_profiles WHERE vendor_id=?', (vendor_id,)).fetchone()
        application = None
        if has_table(conn, 'supplier_application_links'):
            application = conn.execute("""SELECT a.id,a.company,a.status,a.created_at,a.details FROM supplier_application_links l
                                          JOIN supplier_applications a ON a.id=l.application_id WHERE l.vendor_id=?""", (vendor_id,)).fetchone()
        lead = conn.execute('SELECT id,company,source_type,discovered_at FROM discovery_leads WHERE linked_vendor_id=? LIMIT 1', (vendor_id,)).fetchone()
        records = [decoded(r) for r in conn.execute(RECORDS + " WHERE r.vendor_id=? AND r.kind!='message' ORDER BY r.id DESC LIMIT 200", (vendor_id,))]
        stock = [r for r in records if r['kind'] == 'stock']
        verified_ids = {lot['id'] for lot in eligible_stock(conn) if lot['vendor_id'] == vendor_id}
        catalog = []
        jobs = []
        if has_table(conn, 'catalog_products'):
            catalog = conn.execute("""SELECT id,json_extract(data,'$.name') name,json_extract(data,'$.category') category FROM catalog_products
                                      WHERE vendor_id=? AND json_extract(source,'$.demo')=0 ORDER BY id DESC LIMIT 10""", (vendor_id,)).fetchall()
            jobs = conn.execute('SELECT status,count(*) n FROM catalog_jobs WHERE vendor_id=? GROUP BY status', (vendor_id,)).fetchall()
        events = conn.execute("""SELECT p.action,p.detail,p.created_at,u.name actor_name FROM supplier_portal_audit p LEFT JOIN users u ON u.id=p.actor_id
                                 WHERE p.vendor_id=? ORDER BY p.id DESC LIMIT 40""", (vendor_id,)).fetchall()
        duplicates = []
        for other in conn.execute('SELECT id,name,email,website,status FROM vendors WHERE id!=?', (vendor_id,)):
            why = [t for t, same in (('same email', bool(vendor['email']) and (other['email'] or '').strip().casefold() == vendor['email'].strip().casefold()),
                                     ('same company name', identity(other['name'] or '') == identity(vendor['name'] or '')),
                                     ('same website', bool(host_of(vendor['website'])) and host_of(other['website']) == host_of(vendor['website']))) if same]
            if why:
                duplicates.append({'id': other['id'], 'name': other['name'], 'status': other['status'], 'reasons': why})
    lines = json.loads(vendor['product_lines']) if (vendor['product_lines'] or '').startswith('[') else []
    categories = sorted({*lines, *(r['payload'].get('category') for r in records if r['kind'] == 'product' and r['payload'].get('category'))}, key=str.casefold)
    applicant = json.loads(application['details']) if application else {}
    contacts = [c for c in (
        {'label': 'Supplier record', 'name': vendor['name'], 'email': vendor['email'], 'phone': vendor['phone']},
        {'label': 'Portal sign-in', 'name': None, 'email': profile['email'] if profile else None, 'phone': None} if profile else None,
        {'label': 'Application contact', 'name': applicant.get('representative'), 'email': applicant.get('email'),
         'phone': applicant.get('phone') or applicant.get('whatsapp')} if applicant else None) if c]
    return {'vendor': {key: vendor[key] for key in ('id', 'code', 'name', 'legal_name', 'city', 'address', 'website', 'email', 'phone', 'business_type', 'status', 'am_name', 'created_at')},
            'facts': fact, 'profile': dict(profile) if profile else None, 'application': {k: application[k] for k in ('id', 'company', 'status', 'created_at')} if application else None,
            'lead': dict(lead) if lead else None, 'contacts': contacts, 'categories': categories,
            'catalog': {'products': fact['catalog_products'], 'sample': [dict(c) for c in catalog], 'jobs': {j['status']: j['n'] for j in jobs}},
            'stock': [{'id': r['id'], 'title': r['payload'].get('title'), 'quantity': r['payload'].get('quantity'), 'confirmed': r['payload'].get('confirmed'),
                       'valid_until': r['payload'].get('valid_until'), 'decision': r['decision'], 'verified': r['id'] in verified_ids,
                       'age_days': days_since(r['payload'].get('confirmed'))} for r in stock[:20]],
            'documents': [{'id': r['id'], 'revision_id': r['revision_id'], 'title': r['payload'].get('title'), 'decision': r['decision'],
                           'file_kind': r['payload'].get('file_kind'), 'scan_status': r['payload'].get('scan_status'), 'created_at': r['created_at']}
                          for r in records if r['kind'] == 'document'],
            'activity': [dict(e) for e in events], 'duplicates': duplicates}
