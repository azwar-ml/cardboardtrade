"""Supplier applications and their administrative review history."""

from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import re
import sqlite3
from contextlib import closing
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from typing import Literal, Optional

from core.auth import trusted_client_ip
from .api import admin, supplier_reviewer
from .storage import connection, database_path, now

router = APIRouter(prefix='/api/v1/supplier-onboarding')


def migrate(path: Path):
    if not path.is_file():
        raise FileNotFoundError(path)
    with closing(sqlite3.connect(path, timeout=30)) as source:
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_applications'").fetchone():
            return
        backup = path.with_name(f'{path.name}.pre-supplier-onboarding-{uuid4().hex}.bak')
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Supplier onboarding backup failed integrity verification')
        source.executescript("""
          BEGIN IMMEDIATE;
          CREATE TABLE IF NOT EXISTS supplier_applications (
            id TEXT PRIMARY KEY, company TEXT NOT NULL, company_key TEXT NOT NULL,
            email TEXT NOT NULL, phone_key TEXT NOT NULL, domain TEXT NOT NULL,
            registration_key TEXT NOT NULL, details TEXT NOT NULL,
            duplicate_of TEXT REFERENCES supplier_applications(id),
            status TEXT NOT NULL DEFAULT 'Enquiry received',
            assigned_to INTEGER REFERENCES users(id), created_at TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS supplier_applications_created ON supplier_applications(created_at DESC, id);
          CREATE INDEX IF NOT EXISTS supplier_applications_email ON supplier_applications(email);
          CREATE INDEX IF NOT EXISTS supplier_applications_company ON supplier_applications(company_key);
          CREATE INDEX IF NOT EXISTS supplier_applications_phone ON supplier_applications(phone_key);
          CREATE INDEX IF NOT EXISTS supplier_applications_domain ON supplier_applications(domain);
          CREATE INDEX IF NOT EXISTS supplier_applications_registration ON supplier_applications(registration_key);
          CREATE TABLE IF NOT EXISTS supplier_application_events (
            id INTEGER PRIMARY KEY, application_id TEXT NOT NULL REFERENCES supplier_applications(id),
            actor_id INTEGER REFERENCES users(id), action TEXT NOT NULL, reason TEXT NOT NULL,
            created_at TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS supplier_application_history ON supplier_application_events(application_id, id);
          COMMIT;
        """)


class Application(BaseModel):
    company: str = Field(min_length=2, max_length=160)
    representative: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    phone: str = Field(min_length=7, max_length=40)
    whatsapp: str = Field(default='', max_length=40)
    website: str = Field(default='', max_length=250)
    address: str = Field(min_length=3, max_length=300)
    city: str = Field(min_length=2, max_length=100)
    country: Literal['Pakistan']
    business_type: str = Field(min_length=2, max_length=100)
    categories: str = Field(min_length=2, max_length=300)
    manufacturing: str = Field(default='', max_length=1000)
    export: str = Field(default='', max_length=1000)
    registration: str = Field(default='', max_length=100)
    notes: str = Field(default='', max_length=1000)

    @field_validator('*', mode='before')
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
            raise ValueError('Enter a valid business email')
        return value.casefold()


def identity(value):
    return ''.join(character for character in value.casefold() if character.isalnum())


def event(conn, application_id, actor_id, action, reason):
    conn.execute('INSERT INTO supplier_application_events(application_id,actor_id,action,reason,created_at) VALUES(?,?,?,?,?)',
                 (application_id, actor_id, action, reason, now()))


@router.post('/applications', status_code=201, dependencies=[Depends(supplier_reviewer)])
def apply(body: Application, request: Request):
    address = trusted_client_ip(request)
    visitor = hashlib.sha256(address.encode()).hexdigest() if address else None
    phone = re.sub(r'\D', '', body.phone)
    if phone.startswith('00'):
        phone = phone[2:]
    if phone.startswith('0') and len(phone) == 11:
        phone = '92' + phone[1:]
    if not 7 <= len(phone) <= 15:
        raise HTTPException(422, 'Enter a valid phone number')
    domain = ''
    if body.website:
        try:
            url = urlsplit(body.website if '://' in body.website else f'https://{body.website}')
            if url.scheme not in ('https', 'http') or not url.hostname or '.' not in url.hostname or url.username:
                raise ValueError()
            domain = url.hostname.removeprefix('www.')
        except ValueError:
            raise HTTPException(422, 'Enter a valid company website')
    company_key = identity(body.company)
    registration = identity(body.registration)
    application_id = uuid4().hex
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        # Per-visitor limit: the per-email limit below does not stop one visitor using many emails.
        conn.execute('CREATE TABLE IF NOT EXISTS supplier_application_visitors(visitor TEXT NOT NULL,created_at TEXT NOT NULL)')
        conn.execute('CREATE INDEX IF NOT EXISTS supplier_application_visitors_lookup ON supplier_application_visitors(visitor,created_at)')
        conn.execute('DELETE FROM supplier_application_visitors WHERE created_at<?', (cutoff,))
        # Only when the visitor address is trusted; otherwise this would be one limit for the whole site.
        if visitor and conn.execute('SELECT count(*) FROM supplier_application_visitors WHERE visitor=?', (visitor,)).fetchone()[0] >= 10:
            conn.commit()
            raise HTTPException(429, 'Too many applications from this connection. Try again later.')
        if visitor:
            conn.execute('INSERT INTO supplier_application_visitors VALUES(?,?)', (visitor, now()))
        if conn.execute('SELECT count(*) FROM supplier_applications WHERE email=? AND created_at>?', (body.email, cutoff)).fetchone()[0] >= 5:
            raise HTTPException(429, 'Too many applications for this email. Try again later.')
        possible = conn.execute("""
          SELECT id FROM supplier_applications WHERE email=? OR company_key=? OR phone_key=?
            OR (domain=? AND domain!='') OR (registration_key=? AND registration_key!='')
          ORDER BY created_at LIMIT 1
        """, (body.email, company_key, phone, domain, registration)).fetchone()
        conn.execute("""
          INSERT INTO supplier_applications(id,company,company_key,email,phone_key,domain,registration_key,
             details,duplicate_of,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (application_id, body.company, company_key, body.email, phone, domain, registration,
              body.model_dump_json(), possible['id'] if possible else None, now()))
        event(conn, application_id, None, 'Enquiry received', 'Public supplier application')
    return {'id': application_id}


STATUSES = ['Enquiry received', 'Under initial review', 'Contacted', 'More information requested', 'Changes requested', 'Approved', 'Rejected']


def name_column(conn):
    """Real databases have users.name; very small fixture databases may not, so fall back to the email."""
    columns = {row[1] for row in conn.execute('PRAGMA table_info(users)')}
    return 'name' if 'name' in columns else 'email'


def user_name(conn, user_id):
    row = conn.execute(f'SELECT {name_column(conn)} n FROM users WHERE id=?', (user_id,)).fetchone() if user_id else None
    return row['n'] if row else None


def table_exists(conn, name):
    return bool(conn.execute('SELECT 1 FROM sqlite_master WHERE name=?', (name,)).fetchone())


def linked_table(conn):
    return table_exists(conn, 'supplier_application_links')


@router.get('/applications')
def applications(page: int = Query(1, ge=1, le=100000), q: str = Query('', max_length=160),
                 status: str = Query('', max_length=40), assigned: str = Query('', max_length=12), actor=Depends(admin)):
    if status and status not in STATUSES:
        raise HTTPException(422, 'Unknown status')
    where = "(instr(lower(a.company),lower(?))>0 OR instr(lower(a.email),lower(?))>0 OR instr(a.id,lower(?))>0)"
    args = [q.strip(), q.strip(), q.strip().lower()]
    if status:
        where += ' AND a.status=?'
        args.append(status)
    if assigned == 'none':
        where += ' AND a.assigned_to IS NULL'
    elif assigned.isdigit():
        where += ' AND a.assigned_to=?'
        args.append(int(assigned))
    with connection() as conn:
        vendor_column = ("(SELECT vendor_id FROM supplier_application_links l WHERE l.application_id=a.id)"
                         if linked_table(conn) else 'NULL')
        total = conn.execute(f'SELECT count(*) FROM supplier_applications a WHERE {where}', args).fetchone()[0]
        rows = conn.execute(f"""
          SELECT a.id,a.company,a.email,a.status,a.created_at,a.duplicate_of,a.assigned_to,u.{name_column(conn)} assigned_name,
                 json_extract(a.details,'$.city') city, json_extract(a.details,'$.categories') categories,
                 {vendor_column} vendor_id
          FROM supplier_applications a LEFT JOIN users u ON u.id=a.assigned_to
          WHERE {where} ORDER BY a.created_at DESC,a.id LIMIT 26 OFFSET ?
        """, args + [(page - 1) * 25]).fetchall()
        counts = {r['status']: r['n'] for r in conn.execute('SELECT status,count(*) n FROM supplier_applications GROUP BY status')}
        overall = conn.execute('SELECT count(*) FROM supplier_applications').fetchone()[0]
        duplicates = conn.execute('SELECT count(*) FROM supplier_applications WHERE duplicate_of IS NOT NULL').fetchone()[0]
        unassigned = conn.execute('SELECT count(*) FROM supplier_applications WHERE assigned_to IS NULL').fetchone()[0]
    return {'items': [dict(row) for row in rows[:25]], 'more': len(rows) > 25, 'total': total, 'page_size': 25,
            'counts': counts, 'overall': overall, 'duplicates': duplicates, 'unassigned': unassigned, 'statuses': STATUSES}


def duplicate_matches(conn, row):
    """Other applications and existing suppliers that share an identity key with this application."""
    similar = []
    for other in conn.execute("""
      SELECT id,company,status,created_at,email,company_key,phone_key,domain,registration_key FROM supplier_applications
      WHERE id!=? AND (email=? OR company_key=? OR phone_key=? OR (domain=? AND domain!='') OR (registration_key=? AND registration_key!=''))
      ORDER BY created_at LIMIT 10
    """, (row['id'], row['email'], row['company_key'], row['phone_key'], row['domain'], row['registration_key'])):
        why = [label for label, same in (
            ('same email', other['email'] == row['email']), ('same company name', other['company_key'] == row['company_key']),
            ('same phone', other['phone_key'] == row['phone_key']),
            ('same website', bool(row['domain']) and other['domain'] == row['domain']),
            ('same registration number', bool(row['registration_key']) and other['registration_key'] == row['registration_key'])) if same]
        similar.append({'id': other['id'], 'company': other['company'], 'status': other['status'],
                        'created_at': other['created_at'], 'reasons': why})
    vendors = []
    for vendor in (conn.execute('SELECT id,name,email,phone,website,status FROM vendors') if table_exists(conn, 'vendors') else []):
        phone = re.sub(r'\D', '', vendor['phone'] or '')
        phone = '92' + phone[1:] if phone.startswith('0') and len(phone) == 11 else phone
        host = ''
        try:
            site = vendor['website'] or ''
            host = (urlsplit(site if '://' in site else 'https://' + site).hostname or '').removeprefix('www.')
        except ValueError:
            pass
        why = [label for label, same in (
            ('same email', (vendor['email'] or '').strip().casefold() == row['email']),
            ('same company name', identity(vendor['name'] or '') == row['company_key']),
            ('same phone', bool(phone) and phone == row['phone_key']),
            ('same website', bool(host) and host == row['domain'])) if same]
        if why:
            vendors.append({'id': vendor['id'], 'name': vendor['name'], 'status': vendor['status'], 'reasons': why})
    return similar, vendors


@router.get('/applications/{application_id}')
def application(application_id: str, actor=Depends(admin)):
    with connection() as conn:
        row = conn.execute('SELECT * FROM supplier_applications WHERE id=?', (application_id,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Application not found')
        history = conn.execute(f"""
          SELECT e.id,e.actor_id,u.{name_column(conn)} actor_name,e.action,e.reason,e.created_at FROM supplier_application_events e
          LEFT JOIN users u ON u.id=e.actor_id WHERE e.application_id=? ORDER BY e.id DESC
        """, (application_id,)).fetchall()
        similar, vendors = duplicate_matches(conn, row)
        link = conn.execute('SELECT vendor_id FROM supplier_application_links WHERE application_id=?', (application_id,)).fetchone() if linked_table(conn) else None
        vendor = conn.execute('SELECT id,name,status FROM vendors WHERE id=?', (link[0],)).fetchone() if link and table_exists(conn, 'vendors') else None
        invitation = None
        if link and conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_access_tokens'").fetchone():
            invitation = conn.execute("""
              SELECT id,status,created_at,expires_at,consumed_at,revoked_at FROM supplier_access_tokens
              WHERE vendor_id=? AND purpose='invite' ORDER BY created_at DESC LIMIT 1
            """, (link[0],)).fetchone()
        reviewers = conn.execute(f"SELECT id,{name_column(conn)} name FROM users WHERE role='admin' AND active=1 ORDER BY 2").fetchall()
        data = dict(row)
        data['assigned_name'] = user_name(conn, row['assigned_to'])
    for key in ('company_key', 'phone_key', 'registration_key'):
        data.pop(key, None)
    return {'application': data, 'history': [dict(item) for item in history], 'similar': similar, 'vendor_matches': vendors,
            'linked_vendor': dict(vendor) if vendor else None, 'invitation': dict(invitation) if invitation else None,
            'reviewers': [dict(item) for item in reviewers], 'statuses': STATUSES}


class Review(BaseModel):
    action: Literal['Under initial review', 'Contacted', 'More information requested', 'Changes requested',
                    'Approved', 'Rejected', 'Note', 'Assign to me']
    reason: str = Field(min_length=1, max_length=1500)


@router.post('/applications/{application_id}/review')
def review(application_id: str, body: Review, actor=Depends(admin)):
    if not body.reason.strip():
        raise HTTPException(422, 'Enter a reason')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute('SELECT 1 FROM supplier_applications WHERE id=?', (application_id,)).fetchone():
            raise HTTPException(404, 'Application not found')
        if body.action == 'Assign to me':
            conn.execute('UPDATE supplier_applications SET assigned_to=? WHERE id=?', (actor['id'], application_id))
        elif body.action != 'Note':
            conn.execute('UPDATE supplier_applications SET status=? WHERE id=?', (body.action, application_id))
        event(conn, application_id, actor['id'], body.action, body.reason.strip())
    return {'ok': True}


class Assignment(BaseModel):
    user_id: Optional[int] = None
    reason: str = Field(default='', max_length=500)


@router.post('/applications/{application_id}/assign')
def assign(application_id: str, body: Assignment, actor=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute('SELECT 1 FROM supplier_applications WHERE id=?', (application_id,)).fetchone():
            raise HTTPException(404, 'Application not found')
        name = None
        if body.user_id is not None:
            reviewer = conn.execute(f"SELECT {name_column(conn)} name FROM users WHERE id=? AND role='admin' AND active=1", (body.user_id,)).fetchone()
            if not reviewer:
                raise HTTPException(422, 'Choose an active admin as reviewer')
            name = reviewer['name']
        conn.execute('UPDATE supplier_applications SET assigned_to=? WHERE id=?', (body.user_id, application_id))
        event(conn, application_id, actor['id'], 'Reviewer assigned' if name else 'Reviewer removed',
              (name or 'No reviewer') + (f'. {body.reason.strip()}' if body.reason.strip() else ''))
    return {'ok': True}
