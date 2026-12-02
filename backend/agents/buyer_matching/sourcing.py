"""Alternative sourcing: what to do when matching finds no usable verified supplier offer.

An admin turns the missing requirement into a Sourcing Request. The request only stores facts and human decisions.
It never starts supplier research, never contacts anyone, and never invents stock, prices or evidence.
"""
import json
from typing import Literal, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import Field
from agents.buyer_intent.api import user, admin
from .models import Strict
from .storage import connection, settings as config, now, dump, audit
from . import requirements, inventory, service, engine

router = APIRouter(prefix='/sourcing')

STATUSES = ('Open', 'Research queued', 'Candidates found', 'Offers verified', 'Closed', 'Cancelled')
LIVE = ('Open', 'Research queued', 'Candidates found', 'Offers verified')
DISCOVERY_LINK = '/console/admin/agents/supplier-discovery'
BLOCKED_TEXT = 'Blocked: search provider not configured'

# Keyword rules that suggest which kinds of supplier to look for. They are a starting list for a person to review.
CATEGORY_RULES = [
    (('corrugat', 'carton', 'box', 'shipper', 'rsc', 'master', 'e-flute', 'b-flute'), 'Corrugated boxes and cartons'),
    (('folding', 'duplex', 'sbs', 'fbb', 'paperboard', 'cartonboard', 'art board', 'artboard'), 'Folding cartons and paperboard'),
    (('kraft', 'bag', 'wrap', 'sack'), 'Kraft paper and paper bags'),
    (('liner', 'fluting', 'testliner', 'containerboard', 'medium'), 'Containerboard and linerboard'),
    (('tube', 'core', 'cone'), 'Paper tubes and cores'),
    (('tray', 'molded', 'moulded', 'pulp'), 'Moulded pulp and trays'),
    (('label', 'sticker', 'sleeve'), 'Labels and sleeves'),
]
DEFAULT_CATEGORY = 'Cardboard and paper packaging'


def categories_for(payload):
    text = ' '.join(str(payload.get(k) or '') for k in ('product', 'material', 'grade')).lower()
    found = [name for words, name in CATEGORY_RULES if any(w in text for w in words)]
    return found or [DEFAULT_CATEGORY]


def snapshot_of(req, gap):
    p = req['payload']
    return {
        'requirement_id': req['id'], 'buyer_id': req['buyer_id'], 'buyer_name': req['buyer_name'],
        'source_type': req['source_type'], 'source_id': req['source_id'], 'source_version': req['source_version'],
        'product': p.get('product'), 'material': p.get('material'), 'grade': p.get('grade'), 'gsm': p.get('gsm'),
        'dimensions': p.get('dimensions'), 'quantity': p.get('quantity'), 'unit': p.get('unit'),
        'delivery_location': p.get('delivery_location'), 'delivery_date': p.get('delivery_date'),
        'missing': gap['message'], 'match_job_id': gap['job_id'], 'evaluated': gap.get('evaluated'),
        'compatible_offers': gap.get('compatible'),
    }


def provider_state():
    """Read-only look at whether automatic supplier search could run. It never calls a provider."""
    try:
        from agents.supplier_discovery.providers import configuration
        c = configuration()
        return {'configured': bool(c['search_configured']), 'automatic_ready': bool(c['automatic_ready']),
                'errors': list(c['setup_errors'])}
    except Exception:  # discovery not installed or misconfigured: treat as blocked, never as ready
        return {'configured': False, 'automatic_ready': False, 'errors': ['Supplier discovery configuration could not be read.']}


def gap_for(c, req, u, state=None):
    """Return the gap (why matching has not produced a usable supplier offer) or None. Reads only."""
    from . import api as A
    row = c.execute('SELECT id FROM buyer_match_jobs WHERE requirement_id=? ORDER BY id DESC LIMIT 1', (req['id'],)).fetchone()
    if req['status'] != 'Approved' or req['stale']:
        return None
    if not row:
        return None
    job = service.get_job(c, row['id'], u, state)
    if job['status'] != 'Completed' or job['stale'] or job['needs_clarification']:
        return None
    cands = A.candidates(c, job['id'])
    usable = [d for d in cands if d['status'] in engine.COMPATIBLE and not (d['decision'] and d['decision']['action'] in ('Reject', 'Reconfirm Stock'))]
    base = {'job_id': job['id'], 'evaluated': (job.get('result') or {}).get('evaluated'), 'compatible': len(usable)}
    if not usable:
        return {**base, 'code': 'NO_ELIGIBLE_OFFER', 'message': 'No eligible verified supplier offer for this requirement'}
    lists = [dict(r) for r in c.execute("SELECT id,payload,status FROM buyer_match_shortlists WHERE job_id=? AND status!='Rejected'", (job['id'],))]
    complete = [s for s in lists if json.loads(s['payload']).get('complete')]
    if lists and not complete:
        return {**base, 'code': 'SHORTLIST_INCOMPLETE', 'message': 'Saved shortlists do not cover the full quantity'}
    return None


def shape(c, row, u):
    d = dict(row)
    d['snapshot'] = json.loads(d['snapshot'])
    d['categories'] = json.loads(d['categories'])
    d['candidate_count'] = c.execute('SELECT count(*) FROM buyer_sourcing_candidates WHERE request_id=?', (d['id'],)).fetchone()[0]
    return d


def keywords(snap):
    words = [snap.get('product') or '', snap.get('material') or '']
    return {'product': (snap.get('product') or '')[:100], 'keywords': ' '.join(w for w in words[1:] if w)[:200] or None,
            'suggested_query': ' '.join(w for w in words if w)[:200]}


def next_step(req, provider, linked, inv):
    status, state = req['status'], req['research_state']
    if status in ('Closed', 'Cancelled'):
        return {'text': 'This request is finished. Create a new one from the requirement if sourcing is needed again.', 'href': None}
    if status == 'Offers verified':
        return {'text': 'Verified offers exist. Run matching again to see if they fit this requirement.', 'href': None}
    if status == 'Candidates found':
        return {'text': 'Review the linked supplier leads, qualify them, import a genuine catalog and verify stock. When verified inventory exists, mark offers verified.',
                'href': '/console/verified-inventory'}
    if state.startswith('Blocked'):
        return {'text': 'Automatic search is blocked because no search provider key is set. Either add SERPAPI_API_KEY to backend/.env, or open Supplier Discovery and use manual public website URLs. Nothing has run.', 'href': DISCOVERY_LINK}
    if state.startswith('Queued'):
        return {'text': 'Open Supplier Discovery, enter the product and keywords shown here, confirm the search and start it yourself. Nothing runs automatically. Then link the leads it finds.', 'href': DISCOVERY_LINK}
    return {'text': 'Queue supplier research to record the search to run, or link supplier leads you already have.', 'href': None}


def log(c, rid, action, u, detail=None):
    c.execute('INSERT INTO buyer_sourcing_events(request_id,action,detail,actor_id,created_at) VALUES(?,?,?,?,?)', (rid, action, dump(detail or {}), u['id'], now()))
    audit(c, u['id'], 'Sourcing request ' + action, rid, detail)


def load(c, rid, u):
    row = c.execute('SELECT * FROM buyer_sourcing_requests WHERE id=?', (rid,)).fetchone()
    if not row:
        raise HTTPException(404, 'Sourcing request not found')
    requirements.get(c, row['requirement_id'], u)  # buyer access check (a sales user sees only their own buyers)
    return row


class Create(Strict):
    requirement_id: int = Field(gt=0)
    note: str = Field('', max_length=1000)


class Link(Strict):
    lead_id: int = Field(gt=0)
    note: str = Field('', max_length=500)
    version: int = Field(ge=0)


class StatusChange(Strict):
    status: Literal['Candidates found', 'Offers verified', 'Closed', 'Cancelled']
    version: int = Field(ge=0)
    reason: str = Field('', max_length=1000)


class Versioned(Strict):
    version: int = Field(ge=0)


@router.get('/gaps')
def gaps(u=Depends(user)):
    """Every approved requirement whose latest finished match has no usable offer, with its open request if any."""
    from . import api as A
    out = {}
    with connection() as c:
        state = {}
        for r in A.visible_requirements(c, u):
            g = gap_for(c, r, u, state)
            open_row = c.execute("SELECT id,status FROM buyer_sourcing_requests WHERE requirement_id=? AND status IN ('Open','Research queued','Candidates found','Offers verified')", (r['id'],)).fetchone()
            if g or open_row:
                out[str(r['id'])] = {'gap': g, 'request': dict(open_row) if open_row else None}
    return {'items': out}


@router.get('')
def listing(page: int = Query(1, ge=1), status: str = Query('', max_length=40), u=Depends(user)):
    with connection() as c:
        rows = c.execute('SELECT * FROM buyer_sourcing_requests ORDER BY id DESC').fetchall()
        out = []
        for row in rows:
            if status and row['status'] != status:
                continue
            try:
                requirements.get(c, row['requirement_id'], u)
            except HTTPException:
                continue
            out.append(shape(c, row, u))
    return {'items': out[(page - 1) * 20:page * 20], 'total': len(out), 'page': page}


@router.post('', status_code=201)
def create(p: Create, u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        req = requirements.get(c, p.requirement_id, u)
        existing = c.execute("SELECT id FROM buyer_sourcing_requests WHERE requirement_id=? AND status IN ('Open','Research queued','Candidates found','Offers verified')", (p.requirement_id,)).fetchone()
        if existing:
            raise HTTPException(409, f'Sourcing request #{existing["id"]} is already open for this requirement')
        g = gap_for(c, req, u)
        if not g:
            raise HTTPException(409, 'Matching has not shown a gap. Run matching on the current requirement first. A request is only for a finished match with no eligible verified offer, or an incomplete shortlist.')
        snap = snapshot_of(req, g)
        if p.note.strip():
            snap['admin_note'] = p.note.strip()
        t = now()
        rid = c.execute('INSERT INTO buyer_sourcing_requests(requirement_id,job_id,gap_code,snapshot,categories,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                        (req['id'], g['job_id'], g['code'], dump(snap), dump(categories_for(req['payload'])), u['id'], t, t)).lastrowid
        log(c, rid, 'created', u, {'gap': g['code'], 'requirement_id': req['id'], 'match_job_id': g['job_id']})
        return detail_view(c, rid, u)


def detail_view(c, rid, u):
    row = load(c, rid, u)
    d = shape(c, row, u)
    cands = []
    for r in c.execute('SELECT * FROM buyer_sourcing_candidates WHERE request_id=? ORDER BY id', (rid,)):
        lead = c.execute('SELECT id,company,website,city,country,products,status,linked_vendor_id FROM discovery_leads WHERE id=?', (r['lead_id'],)).fetchone()
        item = {'id': r['id'], 'lead_id': r['lead_id'], 'note': r['note'], 'created_at': r['created_at']}
        if lead and u.get('role') == 'admin':  # supplier discovery leads stay admin-only, as in Supplier Discovery
            item['lead'] = {**dict(lead), 'products': json.loads(lead['products'] or '[]')}
        cands.append(item)
    inv = inventory.status(c, config(c))
    prov = provider_state()
    d['candidates'] = cands
    d['events'] = [dict(r) for r in c.execute('SELECT * FROM buyer_sourcing_events WHERE request_id=? ORDER BY id DESC', (rid,))]
    d['provider'] = prov
    d['inventory'] = {'eligible': inv['eligible'], 'code': inv['code']}
    d['research_scope'] = keywords(d['snapshot'])
    d['next_step'] = next_step(d, prov, len(cands), inv)
    d['discovery_link'] = DISCOVERY_LINK
    d['transitions'] = [] if d['status'] in ('Closed', 'Cancelled') else [s for s in ('Candidates found', 'Offers verified', 'Closed', 'Cancelled') if s != d['status']]
    return d


@router.get('/{rid}')
def detail(rid: int, u=Depends(user)):
    with connection() as c:
        return detail_view(c, rid, u)


@router.post('/{rid}/queue-research')
def queue_research(rid: int, p: Versioned, u=Depends(admin)):
    """Records the supplier research to do. It does NOT start discovery; an admin must run it in Supplier Discovery."""
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        row = load(c, rid, u)
        if row['version'] != p.version:
            raise HTTPException(409, 'Sourcing request changed; refresh')
        if row['status'] not in ('Open', 'Research queued', 'Candidates found'):
            raise HTTPException(409, 'Research can only be queued for an open request')
        prov = provider_state()
        if not prov['automatic_ready']:
            state, status = BLOCKED_TEXT, row['status']
            detail_text = ' '.join(prov['errors'])[:400]
        else:
            state, status, detail_text = 'Queued: waiting for an admin to run it in Supplier Discovery', 'Research queued', ''
        c.execute('UPDATE buyer_sourcing_requests SET research_state=?,status=?,version=version+1,updated_at=? WHERE id=?', (state, status, now(), rid))
        log(c, rid, 'research blocked' if state == BLOCKED_TEXT else 'research queued', u, {'state': state, 'detail': detail_text, 'ran_automatically': False})
        return detail_view(c, rid, u)


@router.get('/{rid}/leads')
def find_leads(rid: int, q: str = Query('', max_length=100), u=Depends(admin)):  # supplier leads are admin-only data
    """Read-only list of supplier discovery leads that could be linked to this request."""
    with connection() as c:
        load(c, rid, u)
        sql = "SELECT id,company,website,city,country,products,status,linked_vendor_id FROM discovery_leads WHERE status!='Dismissed' AND status!='Duplicate'"
        args = []
        if q.strip():
            sql += ' AND (company LIKE ? OR products LIKE ? OR city LIKE ?)'
            args += [f'%{q.strip()}%'] * 3
        rows = c.execute(sql + ' ORDER BY id DESC LIMIT 25', args).fetchall()
        return {'items': [{**dict(r), 'products': json.loads(r['products'] or '[]')} for r in rows]}


@router.post('/{rid}/candidates', status_code=201)
def link_lead(rid: int, p: Link, u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        row = load(c, rid, u)
        if row['version'] != p.version:
            raise HTTPException(409, 'Sourcing request changed; refresh')
        if row['status'] not in LIVE:
            raise HTTPException(409, 'This request is finished')
        lead = c.execute('SELECT id,company FROM discovery_leads WHERE id=?', (p.lead_id,)).fetchone()
        if not lead:
            raise HTTPException(404, 'Supplier lead not found')
        if c.execute('SELECT 1 FROM buyer_sourcing_candidates WHERE request_id=? AND lead_id=?', (rid, p.lead_id)).fetchone():
            raise HTTPException(409, 'This lead is already linked')
        c.execute('INSERT INTO buyer_sourcing_candidates(request_id,lead_id,note,linked_by,created_at) VALUES(?,?,?,?,?)', (rid, p.lead_id, p.note.strip(), u['id'], now()))
        c.execute('UPDATE buyer_sourcing_requests SET version=version+1,updated_at=? WHERE id=?', (now(), rid))
        log(c, rid, 'lead linked', u, {'lead_id': p.lead_id, 'company': lead['company']})
        return detail_view(c, rid, u)


@router.post('/{rid}/status')
def change_status(rid: int, p: StatusChange, u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        row = load(c, rid, u)
        if row['version'] != p.version:
            raise HTTPException(409, 'Sourcing request changed; refresh')
        if row['status'] not in LIVE:
            raise HTTPException(409, 'This request is finished')
        if p.status == row['status']:
            raise HTTPException(409, 'Already in this status')
        count = c.execute('SELECT count(*) FROM buyer_sourcing_candidates WHERE request_id=?', (rid,)).fetchone()[0]
        if p.status == 'Candidates found' and not count:
            raise HTTPException(409, 'Link at least one supplier lead before marking candidates found')
        if p.status == 'Offers verified':
            if row['status'] != 'Candidates found':
                raise HTTPException(409, 'Offers can be marked verified only after candidates were found')
            # Verified offers must come from a supplier linked to THIS request's candidates, not from any verified lot
            # anywhere (security review 2026-12-01).
            linked = {r[0] for r in c.execute('''SELECT l.linked_vendor_id FROM buyer_sourcing_candidates s
                JOIN discovery_leads l ON l.id=s.lead_id WHERE s.request_id=? AND l.linked_vendor_id IS NOT NULL''', (rid,))}
            verified = {o.get('vendor_id') for o in inventory.offers(c, config(c)) if o.get('verified')}
            if not linked:
                raise HTTPException(409, 'None of the linked leads is a registered supplier yet. Onboard and verify the supplier first')
            if not (linked & verified):
                raise HTTPException(409, 'No verified inventory from the linked suppliers yet. Verify their stock first, see /console/verified-inventory')
        if p.status in ('Closed', 'Cancelled') and len(p.reason.strip()) < 3:
            raise HTTPException(422, 'Give a short reason')
        c.execute('UPDATE buyer_sourcing_requests SET status=?,close_reason=?,version=version+1,updated_at=? WHERE id=?',
                  (p.status, p.reason.strip() or None if p.status in ('Closed', 'Cancelled') else row['close_reason'], now(), rid))
        log(c, rid, 'status ' + p.status, u, {'from': row['status'], 'reason': p.reason.strip()})
        return detail_view(c, rid, u)


@router.post('/{rid}/rematch', status_code=202)
def rematch(rid: int, p: Versioned, background: BackgroundTasks, u=Depends(admin)):
    """Queue a new match job for the requirement. Only after offers were marked verified."""
    with connection() as c:
        row = load(c, rid, u)
        if row['version'] != p.version:
            raise HTTPException(409, 'Sourcing request changed; refresh')
        if row['status'] != 'Offers verified':
            raise HTTPException(409, 'Mark offers verified before running matching again')
        requirement_id = row['requirement_id']
    job = service.enqueue(requirement_id, u)
    with connection() as c:
        log(c, rid, 'matching re-run', u, {'match_job_id': job['id'], 'job_status': job['status']})
    if job['status'] == 'Queued':
        background.add_task(service.run, job['id'])
    return {'job': {'id': job['id'], 'status': job['status']}}
