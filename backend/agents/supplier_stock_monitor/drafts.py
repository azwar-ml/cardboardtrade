import json
import hashlib
import uuid
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from urllib.parse import quote
from pydantic import Field, field_validator

from agents.supplier_discovery.api import admin
from .mail import config, ResendOutbound, failure_reason
from .models import Strict
from .storage import connection, now
from . import draft_files

router = APIRouter(prefix='/api/v1/stock/drafts', dependencies=[Depends(admin)])

SCHEMA = """
CREATE TABLE IF NOT EXISTS email_drafts (
 id INTEGER PRIMARY KEY, direction TEXT NOT NULL DEFAULT 'outgoing',
 message_type TEXT NOT NULL DEFAULT 'compose', sender TEXT NOT NULL,
 subject TEXT NOT NULL, body_text TEXT NOT NULL, body_html TEXT,
 status TEXT NOT NULL DEFAULT 'Draft', revision INTEGER NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 conversation_id TEXT, related_business_entity TEXT, provider_message_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS email_draft_recipients (
 message_id INTEGER NOT NULL REFERENCES email_drafts(id),
 recipient_type TEXT NOT NULL CHECK(recipient_type IN ('to','cc','bcc')),
 email_address TEXT NOT NULL, display_name TEXT,
 PRIMARY KEY(message_id,email_address)
);
CREATE TABLE IF NOT EXISTS email_draft_attachments (
 id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL REFERENCES email_drafts(id),
 filename TEXT NOT NULL, media_type TEXT NOT NULL, size INTEGER NOT NULL CHECK(size>0),
 content_hash TEXT NOT NULL CHECK(length(content_hash)=64),
 storage_reference TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_draft_revisions (
 message_id INTEGER NOT NULL REFERENCES email_drafts(id), revision_number INTEGER NOT NULL,
 snapshot TEXT NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL,
 edited_by INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(message_id,revision_number)
);
CREATE TABLE IF NOT EXISTS email_draft_attachment_bytes (
 storage_reference TEXT PRIMARY KEY REFERENCES email_draft_attachments(storage_reference) ON DELETE CASCADE,
 content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS email_approvals (
 id INTEGER PRIMARY KEY, draft_id INTEGER NOT NULL REFERENCES email_drafts(id),
 revision INTEGER NOT NULL, content_hash TEXT NOT NULL, snapshot TEXT NOT NULL,
 status TEXT NOT NULL, requested_by INTEGER NOT NULL REFERENCES users(id), requested_at TEXT NOT NULL,
 reviewed_by INTEGER REFERENCES users(id), reviewed_at TEXT, reason TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS email_approval_active ON email_approvals(draft_id)
 WHERE status IN ('Pending Approval','Approved','Sending','Provider Accepted','Submission Outcome Unknown','Failed');
CREATE TABLE IF NOT EXISTS email_send_attempts (
 approval_id INTEGER PRIMARY KEY REFERENCES email_approvals(id), idempotency_key TEXT NOT NULL UNIQUE,
 actor INTEGER NOT NULL REFERENCES users(id), submitted_at TEXT NOT NULL, finished_at TEXT,
 provider_id TEXT UNIQUE, error TEXT
);
CREATE TABLE IF NOT EXISTS email_approval_audit (
 id INTEGER PRIMARY KEY, approval_id INTEGER NOT NULL REFERENCES email_approvals(id),
 actor INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def migrate():
    with connection() as conn:
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        expired = conn.execute("""SELECT s.approval_id,s.actor FROM email_approvals a
            JOIN email_send_attempts s ON s.approval_id=a.id WHERE a.status='Sending'
            AND julianday(s.submitted_at)<julianday('now','-2 minutes')""").fetchall()
        for row in expired:
            conn.execute("UPDATE email_approvals SET status='Submission Outcome Unknown' WHERE id=?", (row['approval_id'],))
            audit_approval(conn, row['approval_id'], row['actor'], 'Recovery marked submission outcome unknown')


class Recipient(Strict):
    recipient_type: Literal['to', 'cc', 'bcc']
    email_address: str
    display_name: Optional[str] = Field(None, max_length=150)

    @field_validator('email_address')
    @classmethod
    def address(cls, value):
        if not re.fullmatch(r"[A-Za-z0-9_+%'-]+(?:\.[A-Za-z0-9_+%'-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+", value) or len(value) > 254:
            raise ValueError('Enter a valid email address')
        return value.lower()


class Draft(Strict):
    sender: str
    subject: str = Field('', max_length=300, pattern=r'^[^\r\n]*$')
    body_text: str = Field('', max_length=50000)
    body_html: Optional[str] = Field(None, max_length=100000)
    related_business_entity: Optional[str] = Field(None, max_length=200)
    recipients: list[Recipient] = Field(default_factory=list, max_length=50)

    @field_validator('sender')
    @classmethod
    def sender_address(cls, value):
        Recipient.address(value)
        return value


class Edit(Draft):
    revision: int = Field(ge=1)


class Discard(Strict):
    revision: int = Field(ge=1)


def read(conn, identity):
    row = conn.execute('SELECT * FROM email_drafts WHERE id=?', (identity,)).fetchone()
    if row is None:
        raise HTTPException(404, 'Draft not found')
    result = dict(row)
    result['recipients'] = [dict(row) for row in conn.execute(
        'SELECT recipient_type,email_address,display_name FROM email_draft_recipients WHERE message_id=? ORDER BY email_address', (identity,))]
    result['attachments'] = [dict(row) for row in conn.execute(
        'SELECT id,filename,media_type,size,content_hash,created_at FROM email_draft_attachments WHERE message_id=? ORDER BY id', (identity,))]
    return result


def require_current(record, revision):
    if record['status'] != 'Draft' or record['revision'] != revision:
        raise HTTPException(409, 'Draft changed or was discarded. Reopen it before editing.')


def record_revision(conn, record, actor, action):
    conn.execute('INSERT INTO email_draft_revisions VALUES(?,?,?,?,?,?)', (
        record['id'], record['revision'], json.dumps(record), action, record['updated_at'], actor))
    return record


def save(payload, actor, identity=None):
    if payload.sender != config()['from']:
        raise HTTPException(422, 'Select the configured sender')
    recipients = sorted((r.model_dump() for r in payload.recipients), key=lambda r: r['email_address'])
    if len({r['email_address'] for r in recipients}) != len(recipients):
        raise HTTPException(422, 'Use each recipient address only once')
    fields = payload.model_dump(exclude={'recipients', 'revision'})
    values = tuple(fields[k] for k in ('sender','subject','body_text','body_html','related_business_entity'))
    stamp = now()
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if identity is None:
            identity = conn.execute("""INSERT INTO email_drafts
                (sender,subject,body_text,body_html,related_business_entity,revision,created_at,updated_at)
                VALUES(?,?,?,?,?,1,?,?)""", (*values, stamp, stamp)).lastrowid
            action = 'Created'
        else:
            current = read(conn, identity)
            require_current(current, payload.revision)
            if (current['related_business_entity'] or '').startswith('quote:') and not (payload.related_business_entity or '').startswith('quote:'):
                raise HTTPException(409, 'A commercial quote draft must remain linked to a pricing evaluation')
            if all(current[k] == v for k, v in fields.items()) and current['recipients'] == recipients:
                return current
            invalidate(conn, identity, actor, 'Approval Invalidated')
            conn.execute("""UPDATE email_drafts SET sender=?,subject=?,body_text=?,body_html=?,
                related_business_entity=?,revision=revision+1,updated_at=? WHERE id=?""", (*values, stamp, identity))
            conn.execute('DELETE FROM email_draft_recipients WHERE message_id=?', (identity,))
            action = 'Edited'
        conn.executemany('INSERT INTO email_draft_recipients VALUES(?,?,?,?)', [
            (identity, r['recipient_type'], r['email_address'], r['display_name']) for r in recipients])
        return record_revision(conn, read(conn, identity), actor, action)


@router.get('')
def listing():
    with connection() as conn:
        return {'sender': config()['from'], 'rows': [dict(row) for row in conn.execute(
            """SELECT d.id,d.subject,d.status,d.revision,d.sender,d.created_at,d.updated_at,
              (SELECT group_concat(r.email_address, ', ') FROM email_draft_recipients r WHERE r.message_id=d.id) recipient_summary,
              (SELECT count(*) FROM email_draft_attachments f WHERE f.message_id=d.id) attachment_count,
              COALESCE((SELECT a.status FROM email_approvals a WHERE a.draft_id=d.id ORDER BY a.id DESC LIMIT 1),'Not requested') approval_status
              FROM email_drafts d ORDER BY d.updated_at DESC,d.id DESC""")]}


@router.post('', status_code=201)
def create(payload: Draft, user=Depends(admin)):
    return save(payload, user['id'])


@router.get('/{identity}')
def detail(identity: int):
    with connection() as conn:
        return read(conn, identity)


@router.post('/{identity}')
def edit(identity: int, payload: Edit, user=Depends(admin)):
    return save(payload, user['id'], identity)


@router.post('/{identity}/discard')
def discard(identity: int, payload: Discard, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        require_current(read(conn, identity), payload.revision)
        invalidate(conn, identity, user['id'], 'Cancelled')
        conn.execute("UPDATE email_drafts SET status='Discarded',revision=revision+1,updated_at=? WHERE id=?", (now(), identity))
        return record_revision(conn, read(conn, identity), user['id'], 'Discarded')


@router.post('/{identity}/duplicate', status_code=201)
def duplicate(identity: int, payload: Discard, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        source = read(conn, identity)
        if source['revision'] != payload.revision:
            raise HTTPException(409, 'Draft changed; refresh before duplicating')
        stamp = now()
        copy_id = conn.execute("""INSERT INTO email_drafts
          (sender,subject,body_text,body_html,related_business_entity,revision,created_at,updated_at)
          VALUES(?,?,?,?,?,1,?,?)""", (source['sender'], source['subject'], source['body_text'],
          source['body_html'], source['related_business_entity'], stamp, stamp)).lastrowid
        conn.executemany('INSERT INTO email_draft_recipients VALUES(?,?,?,?)', [
            (copy_id, item['recipient_type'], item['email_address'], item['display_name'])
            for item in source['recipients']])
        for attachment in source['attachments']:
            row = conn.execute('SELECT * FROM email_draft_attachments WHERE id=? AND message_id=?',
                               (attachment['id'], identity)).fetchone()
            # The byte object is immutable and content-addressed; each copy gets distinct metadata.
            reference = uuid.uuid4().hex
            data = conn.execute('SELECT content FROM email_draft_attachment_bytes WHERE storage_reference=?',
                                (row['storage_reference'],)).fetchone()
            conn.execute("""INSERT INTO email_draft_attachments
              (message_id,filename,media_type,size,content_hash,storage_reference,created_at)
              VALUES(?,?,?,?,?,?,?)""", (copy_id, row['filename'], row['media_type'], row['size'],
              row['content_hash'], reference, stamp))
            if not data:
                # Raising rolls back the whole transaction, so no half-copied draft is left behind.
                raise HTTPException(409, f"Attachment {row['filename']} has no stored content; the draft cannot be duplicated")
            conn.execute('INSERT INTO email_draft_attachment_bytes VALUES(?,?)', (reference, data['content']))
        action = 'Duplicated with attachments' if source['attachments'] else 'Duplicated'
        return record_revision(conn, read(conn, copy_id), user['id'], action)


@router.get('/{identity}/revisions')
def revisions(identity: int):
    with connection() as conn:
        read(conn, identity)
        return [dict(row, snapshot=json.loads(row['snapshot'])) for row in conn.execute(
            'SELECT * FROM email_draft_revisions WHERE message_id=? ORDER BY revision_number DESC', (identity,))]


class ApprovalAction(Discard):
    action: Literal['request','approve','reject','send']
    approval_id: Optional[int] = None
    reason: str = Field('', max_length=1000)
    confirmation: str = Field('', max_length=40)


@router.post('/{identity}/attachments')
def upload(identity: int, revision: int, files: list[UploadFile], replace_id: Optional[int] = None, user=Depends(admin)):
    if not files or len(files) > draft_files.MAX_COUNT or (replace_id is not None and len(files) != 1):
        raise HTTPException(422, 'Select up to ten files, or one file to replace an attachment')
    uploads = []
    for file in files:
        data = file.file.read(draft_files.MAX_FILE + 1)
        name = file.filename
        uploads.append((name, draft_files.validate(name, data), data))
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        record = read(conn, identity)
        require_current(record, revision)
        retained = [item for item in record['attachments'] if item['id'] != replace_id]
        if replace_id is not None and len(retained) == len(record['attachments']):
            raise HTTPException(404, 'Attachment not found')
        if len(retained) + len(uploads) > draft_files.MAX_COUNT or (
            sum(item['size'] for item in retained) + sum(len(item[2]) for item in uploads) > draft_files.MAX_TOTAL
        ):
            raise HTTPException(413, 'A draft supports ten attachments and 15 MiB total')
        if replace_id is not None:
            conn.execute('DELETE FROM email_draft_attachments WHERE id=? AND message_id=?', (replace_id, identity))
        for name, media, data in uploads:
            reference = uuid.uuid4().hex
            conn.execute("""INSERT INTO email_draft_attachments(id,message_id,filename,media_type,size,content_hash,storage_reference,created_at)
                VALUES(?,?,?,?,?,?,?,?)""", (int(reference[:12],16),identity,name,media,len(data),hashlib.sha256(data).hexdigest(),reference,now()))
            conn.execute('INSERT INTO email_draft_attachment_bytes VALUES(?,?)', (reference,data))
        return attachment_revision(conn, identity, user['id'], 'Attachment replaced' if replace_id is not None else 'Attachments added')


@router.get('/{identity}/attachments/{attachment_id}')
def download(identity: int, attachment_id: int):
    with connection() as conn:
        conn.execute('BEGIN')
        attachment = find_attachment(conn, identity, attachment_id)
        data = draft_files.verified_bytes(conn, identity, attachment)
    return Response(data, media_type='application/octet-stream', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(attachment['filename'],safe=''),
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    })


@router.post('/{identity}/attachments/{attachment_id}/remove')
def remove_attachment(identity: int, attachment_id: int, payload: Discard, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        require_current(read(conn, identity), payload.revision)
        find_attachment(conn, identity, attachment_id)
        conn.execute('DELETE FROM email_draft_attachments WHERE id=? AND message_id=?', (attachment_id,identity))
        return attachment_revision(conn, identity, user['id'], 'Attachment removed')


def find_attachment(conn, identity, attachment_id):
    item = conn.execute('SELECT * FROM email_draft_attachments WHERE id=? AND message_id=?', (attachment_id,identity)).fetchone()
    if not item:
        raise HTTPException(404, 'Attachment not found')
    return item


def attachment_revision(conn, identity, actor, action):
    invalidate(conn, identity, actor, 'Approval Invalidated')
    conn.execute('UPDATE email_drafts SET revision=revision+1,updated_at=? WHERE id=?', (now(),identity))
    return record_revision(conn, read(conn, identity), actor, action)


def audit_approval(conn, identity, actor, state):
    conn.execute('INSERT INTO email_approval_audit(approval_id,actor,action,created_at) VALUES(?,?,?,?)',
                 (identity, actor, state, now()))


def invalidate(conn, draft_id, actor, state):
    for row in conn.execute('SELECT id,status FROM email_approvals WHERE draft_id=?', (draft_id,)).fetchall():
        if row['status'] in ('Sending','Provider Accepted','Submission Outcome Unknown','Failed'):
            raise HTTPException(409, 'Draft has a submission attempt. Review it in Outbox.')
        if row['status'] in ('Pending Approval','Approved'):
            conn.execute('UPDATE email_approvals SET status=? WHERE id=?', (state,row['id']))
            audit_approval(conn,row['id'],actor,state)


def snapshot(record):
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


_COMMERCIAL_LINK = re.compile(r'^(?:quote|quotation|rfq|shortlist|allocation|offer|pricing)\s*[:/#-]', re.I)
_OFFER = re.compile(r'\b(?:quotations?|pro[ -]?forma|commercial offer|price quote|price list|sales proposal)\b', re.I)
_AMOUNT = re.compile(r'(?:\b(?:USD|PKR|EUR|GBP|AED|SAR|CNY|INR|CAD|AUD)\s*[:=]?\s*\d|[$€£]\s*\d|\d\s*(?:USD|PKR|EUR|GBP|AED|SAR|CNY|INR|CAD|AUD)\b)', re.I)
_PRICE = re.compile(r'\b(?:unit price|selling price|price per|total price|grand total)\b', re.I)
_COMMERCIAL_FILENAME = re.compile(r'\b(?:quote|quotation|offer|pricing|pro[ -]?forma|rfq|price[ -]?list)\b', re.I)
_PER_UNIT = re.compile(r'\b(?:at|for)\s*\d+(?:[.,]\d+)?\s*(?:/|per\b|each\b)', re.I)


def requires_quote_binding(conn, record):
    entity = (record.get('related_business_entity') or '').strip()
    if _COMMERCIAL_LINK.search(entity):
        return True
    fragments = [record['subject'] or '', record['body_text'] or '']
    for attachment in record['attachments']:
        if _COMMERCIAL_FILENAME.search(re.sub(r'[_-]', ' ', attachment['filename'])):
            return True
        if attachment['media_type'] not in ('text/plain', 'text/csv'):
            return True  # The release gate cannot establish content for opaque attachments.
        data = draft_files.verified_bytes(conn, record['id'], attachment)
        try:
            fragments.append(data.decode('utf-8-sig'))
        except UnicodeError:
            return True
    text = '\n'.join(fragments)
    return bool(_OFFER.search(text) or _AMOUNT.search(text) or _PRICE.search(text) or _PER_UNIT.search(text))


def contains_offer_price(subject, body):
    text = subject + '\n' + body
    return bool(_AMOUNT.search(text) or _PER_UNIT.search(text)
                or re.search(r'\b(?:commercial offer|pro[ -]?forma|selling price)\b', text, re.I))


def require_release_binding(conn, record, digest, user):
    from agents.operations.api import verify_draft_binding
    verify_draft_binding(conn, record['id'], record['revision'], digest, user,
                         record.get('related_business_entity'),
                         required=requires_quote_binding(conn, record))


def approval_row(conn, identity):
    row = dict(conn.execute("""SELECT a.*,s.provider_id,s.submitted_at,s.finished_at,s.error
        FROM email_approvals a LEFT JOIN email_send_attempts s ON s.approval_id=a.id WHERE a.id=?""",
        (identity,)).fetchone())
    row['snapshot'] = json.loads(row['snapshot'])
    row['audit'] = [dict(item) for item in conn.execute(
        'SELECT * FROM email_approval_audit WHERE approval_id=? ORDER BY id', (identity,))]
    row['delivery'] = delivery_evidence(conn, row['provider_id'])
    return row


def delivery_evidence(conn, provider_id):
    if not provider_id:
        return None
    # Provider acceptance remains in the send attempt. A separate signed
    # webhook ledger records delivery, including callbacks arriving early.
    precedence = {
        'email.sent': (1, 'Sent'),
        'email.delivery_delayed': (2, 'Delivery delayed'),
        'email.delivered': (3, 'Delivered'),
        'email.failed': (4, 'Delivery failed'),
        'email.bounced': (5, 'Bounced'),
        'email.suppressed': (5, 'Suppressed'),
        'email.complained': (6, 'Complained'),
    }
    evidence = conn.execute("""SELECT id,kind,created_at FROM stock_delivery_events
        WHERE provider_id=? AND kind IN ('email.sent','email.delivery_delayed','email.delivered',
            'email.failed','email.bounced','email.suppressed','email.complained')
        ORDER BY created_at DESC,id DESC""", (provider_id,))
    event = max(evidence, key=lambda item:precedence[item['kind']][0], default=None)
    return {**dict(event), 'status':precedence[event['kind']][1]} if event else None


@router.get('/{identity}/approvals')
def approvals(identity: int):
    with connection() as conn:
        read(conn, identity)
        return [approval_row(conn,r['id']) for r in conn.execute(
            'SELECT id FROM email_approvals WHERE draft_id=? ORDER BY id DESC', (identity,))]


@router.get('/outbox/list')
def outbox(q: str = '', status: str = '', page: int = 1):
    if page < 1 or page > 100000:
        raise HTTPException(422, 'Invalid page')
    with connection() as conn:
        rows = conn.execute("""SELECT a.id FROM email_approvals a LEFT JOIN email_send_attempts s ON s.approval_id=a.id
            WHERE (?='' OR a.status=?) AND (a.snapshot LIKE ? OR s.provider_id LIKE ?)
            ORDER BY a.id DESC LIMIT 21 OFFSET ?""",
            (status,status,'%'+q[:100]+'%','%'+q[:100]+'%',(page-1)*20)).fetchall()
        return {'rows':[approval_row(conn,r['id']) for r in rows[:20]], 'more':len(rows)>20,
                'supplier_access':supplier_access_rows(conn,q,status,page)}


def mask_email(address):
    name,_,domain = (address or '').partition('@')
    return (name[:1]+'***@'+domain) if domain else '***'


def supplier_access_rows(conn,q,status,page):
    """Supplier portal invitations and password resets for the Outbox. Read only. Never returns the token, its digest or its id."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_access_tokens'").fetchone():
        return []
    rows = conn.execute("""SELECT t.id,t.email,t.purpose,t.status,t.created_at,t.expires_at,t.consumed_at,t.revoked_at,
            (t.provider_id IS NOT NULL AND t.provider_id!='') has_ref,v.name supplier FROM supplier_access_tokens t
        LEFT JOIN vendors v ON v.id=t.vendor_id
        WHERE (?='' OR t.status=?) AND (?='' OR t.email LIKE ? OR v.name LIKE ?)
        ORDER BY t.created_at DESC LIMIT 20 OFFSET ?""",
        (status,status,q[:100],'%'+q[:100]+'%','%'+q[:100]+'%',(page-1)*20)).fetchall()
    return [{'ref':hashlib.sha256(r['id'].encode()).hexdigest()[:8],'type':'Supplier access',
             'purpose':'Invitation' if r['purpose']=='invite' else 'Password reset','recipient':mask_email(r['email']),
             'supplier':r['supplier'],'status':'Accepted' if r['consumed_at'] else 'Revoked' if r['revoked_at'] else r['status'],
             'created_at':r['created_at'],'expires_at':r['expires_at'],'provider_reference':bool(r['has_ref'])} for r in rows]


@router.post('/{identity}/approvals')
def approval_action(identity: int, payload: ApprovalAction, user=Depends(admin)):
    actor = user['id']
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        record = read(conn, identity)
        require_current(record, payload.revision)
        content = snapshot(record)
        digest = hashlib.sha256(content.encode()).hexdigest()
        if payload.action == 'request':
            active = conn.execute("""SELECT id FROM email_approvals WHERE draft_id=?
                AND status NOT IN ('Rejected','Cancelled','Approval Invalidated')""", (identity,)).fetchone()
            if active:
                return approval_row(conn,active['id'])
            validate_sendable(conn, record)
            require_release_binding(conn, record, digest, user)
            approval_id = conn.execute("""INSERT INTO email_approvals
                (draft_id,revision,content_hash,snapshot,status,requested_by,requested_at)
                VALUES(?,?,?,?,'Pending Approval',?,?)""", (identity,payload.revision,digest,content,actor,now())).lastrowid
            audit_approval(conn,approval_id,actor,'Pending Approval')
            return approval_row(conn,approval_id)
        approval_id = payload.approval_id
        row = conn.execute('SELECT * FROM email_approvals WHERE id=? AND draft_id=?',(approval_id,identity)).fetchone()
        if not row or row['revision'] != payload.revision or row['content_hash'] != digest:
            raise HTTPException(409,'Approval does not match this draft revision')
        if payload.action in ('approve','reject'):
            if row['status'] != 'Pending Approval':
                raise HTTPException(409,'Approval is no longer pending')
            if payload.action == 'reject' and not payload.reason:
                raise HTTPException(422,'Enter a rejection reason')
            if payload.action == 'approve':
                validate_sendable(conn, record)
                require_release_binding(conn, record, digest, user)
            state = 'Approved' if payload.action == 'approve' else 'Rejected'
            conn.execute('UPDATE email_approvals SET status=?,reviewed_by=?,reviewed_at=?,reason=? WHERE id=?',
                         (state,actor,now(),payload.reason or None,approval_id))
            audit_approval(conn,approval_id,actor,state)
            return approval_row(conn,approval_id)
        if payload.confirmation != 'SEND LIVE':
            raise HTTPException(422,'Explicit send confirmation is required')
        if conn.execute('SELECT 1 FROM email_send_attempts WHERE approval_id=?',(approval_id,)).fetchone():
            return approval_row(conn,approval_id)
        if row['status'] != 'Approved':
            raise HTTPException(409,'Approve this exact draft revision before sending')
        message = validate_sendable(conn, record, encode=True)
        from agents.operations.api import enforce_action
        require_release_binding(conn, record, digest, user)
        enforce_action(conn, 'commercial_outbound', identity, actor, [digest, approval_id])
        if not config()['live_ready']:
            raise HTTPException(503,'Resend live sending is disabled. Verify sender domain and backend authorization.')
        count = conn.execute("SELECT count(*) FROM email_send_attempts WHERE julianday(submitted_at)>=julianday('now','-1 day')").fetchone()[0]
        if count >= 10:
            raise HTTPException(429,'Manual email submission limit reached')
        key = 'admin-draft-'+uuid.uuid4().hex
        conn.execute('INSERT INTO email_send_attempts(approval_id,idempotency_key,actor,submitted_at) VALUES(?,?,?,?)',
                     (approval_id,key,actor,now()))
        conn.execute("UPDATE email_approvals SET status='Sending' WHERE id=?",(approval_id,))
        audit_approval(conn,approval_id,actor,'Sending')
    provider_id = error = None
    try:
        provider_id = ResendOutbound().submit(message,key,payload.confirmation)['id']
        state = 'Provider Accepted'
    except Exception as exc:
        error = failure_reason(exc)
        state = 'Failed' if getattr(exc,'definite_rejection',False) else 'Submission Outcome Unknown'
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('UPDATE email_send_attempts SET provider_id=?,error=?,finished_at=? WHERE approval_id=?',
                     (provider_id,error,now(),approval_id))
        conn.execute('UPDATE email_approvals SET status=? WHERE id=?',(state,approval_id))
        audit_approval(conn,approval_id,actor,state)
        return approval_row(conn,approval_id)


def suppression_reason(conn, address):
    """Return why this address must not be emailed, or None. Covers contact flags, supplier opt-out/exclusion and bounce/complaint history."""
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'stock_messages' in tables and not {'direction', 'recipient', 'provider_id'} <= {row[1] for row in conn.execute('PRAGMA table_info(stock_messages)')}:
        tables.discard('stock_messages')  # minimal schemas used by isolated tests
    address = address.lower()
    if 'stock_contacts' in tables:
        if conn.execute('SELECT 1 FROM stock_contacts WHERE lower(email)=? AND do_not_contact=1', (address,)).fetchone():
            return 'is marked do not contact'
        if 'stock_policies' in tables and conn.execute('''SELECT 1 FROM stock_contacts c JOIN stock_policies p ON p.vendor_id=c.vendor_id
                WHERE lower(c.email)=? AND (p.opted_out=1 OR p.excluded=1)''', (address,)).fetchone():
            return 'belongs to a supplier that opted out or is excluded'
    if 'stock_messages' in tables and conn.execute(
            "SELECT 1 FROM stock_messages WHERE direction='outgoing' AND lower(recipient)=? AND status IN ('Bounced','Complained')",
            (address,)).fetchone():
        return 'has bounced or complained about earlier email'
    if {'stock_messages', 'stock_delivery_events'} <= tables and conn.execute(
            '''SELECT 1 FROM stock_messages m JOIN stock_delivery_events e ON e.provider_id=m.provider_id
               WHERE lower(m.recipient)=? AND e.kind IN ('email.bounced','email.complained','email.suppressed')''', (address,)).fetchone():
        return 'has a bounce, complaint or suppression event on record'
    # Admin draft sends record the provider id in email_send_attempts (not stock_messages), so look there too.
    if {'stock_delivery_events', 'email_send_attempts', 'email_approvals', 'email_draft_recipients'} <= tables and conn.execute(
            '''SELECT 1 FROM stock_delivery_events e
               JOIN email_send_attempts s ON s.provider_id=e.provider_id
               JOIN email_approvals a ON a.id=s.approval_id
               JOIN email_draft_recipients r ON r.message_id=a.draft_id
               WHERE lower(r.email_address)=? AND e.kind IN ('email.bounced','email.complained','email.suppressed')''', (address,)).fetchone():
        return 'has a bounce, complaint or suppression event on record'
    return None


def validate_sendable(conn, record, encode=False):
    sender = config()['from']
    if record['sender'] != sender:
        raise HTTPException(422,'Draft sender does not match the configured sender')
    Recipient.address(sender)
    attachments = draft_files.provider_attachments(conn, record['id'], record['attachments'], encode)
    recipients = {kind: [] for kind in ('to','cc','bcc')}
    for item in record['recipients']:
        recipient = Recipient.model_validate(item)
        recipients[recipient.recipient_type].append(recipient.email_address)
        reason = suppression_reason(conn, recipient.email_address)
        if reason:
            raise HTTPException(422, f'Cannot send: {recipient.email_address} {reason}. Remove this recipient (suppressed: do not contact).')
    if not recipients['to'] or not record['subject'] or not record['body_text']:
        raise HTTPException(422,'A To address, subject and plain-text body are required')
    if record['body_html']:
        raise HTTPException(422,'Save a plain-text-only draft before sending')
    return {'from':sender,'subject':record['subject'],'text':record['body_text'],
            **({'attachments': attachments} if attachments else {}),
            **{kind: addresses for kind,addresses in recipients.items() if addresses}}
