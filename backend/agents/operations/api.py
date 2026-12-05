"""Admin-only Operations policies and durable, atomic evaluations."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional, Union
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, TypeAdapter

from agents.buyer_matching import inventory
from agents.buyer_matching.api import candidates, shortlist_data
from agents.buyer_matching.normalization import quantity
from agents.buyer_matching.storage import digest, dump, settings
from agents.supplier_discovery.api import admin
from agents.supplier_discovery.storage import connection, now

from . import pricing, quote_pilot

router = APIRouter(prefix='/api/v1/operations', dependencies=[Depends(admin)])
Agent = Literal['pricing', 'compliance']
Outcome = Literal['Block', 'Needs Review', 'Warning', 'Allow']
QuoteInput = Union[pricing.Quote, pricing.MultiQuote]
quote_input = TypeAdapter(QuoteInput)


class CompliancePolicy(pricing.StrictModel):
    stock_quarantine: Outcome
    unverified_catalog: Outcome
    quote_authorization: Optional[Literal['Allow', 'Block']] = None
    protected_actions: dict[Literal['supplier_qualification', 'catalog_publication', 'inventory_approval',
        'rfq_progression', 'buyer_matching', 'buyer_requirement_approval', 'shortlist_approval', 'pricing_exception',
        'commercial_outbound', 'agent_configuration'],
        Literal['Allow', 'Block', 'Needs Review']] = Field(default_factory=dict)
    reason: str = Field(min_length=8, max_length=500)


class Review(pricing.StrictModel):
    action: Literal['Approve', 'Reject']
    reason: str = Field(min_length=8, max_length=500)


class QuoteAuthorization(pricing.StrictModel):
    evaluation_id: int
    guard_evaluation_id: int
    correlation_id: str
    decision: Literal['Allow', 'Block', 'Needs Review']
    codes: list[str]


class DraftBinding(pricing.StrictModel):
    draft_id: int = Field(gt=0)
    revision: int = Field(ge=1)


def migrate():
    with connection() as conn:
        schema = Path(__file__).with_name('schema.sql').read_text(encoding='ascii')
        conn.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')


def policy(conn, agent):
    row = conn.execute('SELECT * FROM ops_policy_versions WHERE agent=? ORDER BY id DESC LIMIT 1', (agent,)).fetchone()
    return decode(row, 'payload') if row else None


def decode(row, *fields):
    result = dict(row)
    for field in fields:
        result[field] = json.loads(result[field])
    return result


def audit(conn, agent, action, actor, policy_id=None, evaluation_id=None):
    conn.execute('''INSERT INTO ops_audit(agent,action,policy_id,evaluation_id,actor_id,created_at)
                    VALUES(?,?,?,?,?,?)''', (agent, action, policy_id, evaluation_id, actor, now()))


def configure(agent, payload, actor):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        old = policy(conn, agent)
        if agent == 'pricing':
            enforce_configuration(conn, 'pricing', actor, old, payload.model_dump(mode='json'))
        if old and old['payload'] == payload.model_dump(mode='json'):
            return old
        cursor = conn.execute('INSERT INTO ops_policy_versions(agent,payload,actor_id,created_at) VALUES(?,?,?,?)',
                              (agent, payload.model_dump_json(), actor, now()))
        audit(conn, agent, 'Policy version saved', actor, cursor.lastrowid)
        return policy(conn, agent)


def persist(conn, agent, current_policy, source, request, result, actor, source_version):
    policy_id = current_policy['id'] if current_policy else None
    result = {**result, 'source_version': source_version}
    key = digest([agent, policy_id, source, source_version, request, result])
    row = conn.execute('SELECT * FROM ops_evaluations WHERE fingerprint=?', (key,)).fetchone()
    if row:
        return decode(row, 'request', 'result')
    cursor = conn.execute('''INSERT INTO ops_evaluations(agent,policy_id,fingerprint,correlation_id,
        source_ref,request,result,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)''',
        (agent, policy_id, key, str(uuid4()), source, dump(request), dump(result), actor, now()))
    audit(conn, agent, 'Evaluation completed', actor, policy_id, cursor.lastrowid)
    row = conn.execute('SELECT * FROM ops_evaluations WHERE id=?', (cursor.lastrowid,)).fetchone()
    return decode(row, 'request', 'result')


@router.get('/{agent}/summary')
def summary(agent: Agent):
    with connection() as conn:
        current = policy(conn, agent)
        count = conn.execute('SELECT count(*) FROM ops_evaluations WHERE agent=?', (agent,)).fetchone()[0]
        pending = conn.execute("""SELECT count(*) FROM ops_evaluations e
            LEFT JOIN ops_decisions d ON d.evaluation_id=e.id
            WHERE e.agent=? AND e.policy_id=? AND json_extract(e.result,'$.decision')='Needs Review'
            AND d.action IS NULL AND e.source_ref NOT LIKE 'quote-authorization:%'""",
            (agent, current['id'] if current else None)).fetchone()[0]
        inventory_status = inventory.status(conn, settings(conn)) if agent == 'pricing' else None
        missing_inventory = inventory_status and inventory_status['code'] == 'NO_VERIFIED_INVENTORY'
        status = 'Setup Required' if not current or missing_inventory else 'Needs Review' if pending else 'Active'
        return {'status':status, 'policy':current, 'evaluations':count, 'pending':pending, 'inventory':inventory_status}


@router.get('/{agent}/history')
def history(agent: Agent, page: int = Query(1, ge=1, le=1000000), outcome: Optional[Outcome] = None,
            view: Literal['all','margin','exceptions','pending','communications','integrity'] = 'all'):
    with connection() as conn:
        args = (agent, outcome, outcome)
        predicate = "e.agent=? AND (? IS NULL OR json_extract(e.result,'$.decision')=?)"
        views = {
            'all': '1',
            'margin': "EXISTS (SELECT 1 FROM json_each(e.result,'$.calculation'))",
            'exceptions': "json_array_length(e.result,'$.findings')>0",
            'pending': "json_extract(e.result,'$.decision')='Needs Review' AND d.action IS NULL AND e.source_ref NOT LIKE 'quote-authorization:%'",
            'communications': "EXISTS (SELECT 1 FROM json_each(e.result,'$.findings') f WHERE json_extract(f.value,'$.code')='INBOUND_QUARANTINE')",
            'integrity': "EXISTS (SELECT 1 FROM json_each(e.result,'$.findings') f WHERE json_extract(f.value,'$.code')='UNVERIFIED_CATALOG')",
        }
        selection = ''' FROM ops_evaluations e LEFT JOIN ops_decisions d ON d.evaluation_id=e.id WHERE ''' + predicate + ' AND ' + views[view]
        count = conn.execute('SELECT count(*)' + selection, args).fetchone()[0]
        rows = conn.execute('SELECT e.*,d.action AS review_action' + selection +
            ' ORDER BY e.id DESC LIMIT 20 OFFSET ?', (*args, (page-1)*20))
        return {'items':[decode(row, 'request', 'result') for row in rows], 'total':count}


@router.get('/{agent}/audit')
def activity(agent: Agent, page: int = Query(1, ge=1, le=1000000)):
    with connection() as conn:
        count = conn.execute('SELECT count(*) FROM ops_audit WHERE agent=?', (agent,)).fetchone()[0]
        rows = conn.execute('SELECT * FROM ops_audit WHERE agent=? ORDER BY id DESC LIMIT 20 OFFSET ?', (agent,(page-1)*20))
        return {'items':[dict(row) for row in rows], 'total':count}


@router.post('/pricing/policy')
def pricing_settings(payload: pricing.PricingPolicy, user=Depends(admin)):
    from core.profit_policy import DEFAULT_BAND
    if not DEFAULT_BAND[0] <= payload.minimum_margin <= DEFAULT_BAND[1]:
        raise HTTPException(422, f'Minimum margin must be between {DEFAULT_BAND[0]} and {DEFAULT_BAND[1]} percent (owner band, D-009)')
    return configure('pricing', payload, user['id'])


@router.post('/compliance/policy')
def compliance_settings(payload: CompliancePolicy, user=Depends(admin)):
    return configure('compliance', payload, user['id'])


@router.post('/pricing/evaluate')
def price(payload: QuoteInput, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        current = policy(conn, 'pricing')
        source, result, version = quote_result(conn, payload, current, user)
        return persist(conn, 'pricing', current, source, payload.model_dump(mode='json'), result, user['id'], version)


def quote_result(conn, payload, current, user):
    at = datetime.now(timezone.utc)
    rules = pricing.PricingPolicy.model_validate(current['payload']) if current else None
    if isinstance(payload, pricing.MultiQuote):
        return multi_quote_result(conn, payload, rules, user, at)
    offer = next((item for item in inventory.offers(conn, settings(conn), at)
                  if item['catalog_id'] == payload.catalog_id), None)
    result = pricing.evaluate(payload, offer, rules, at)
    source = 'catalog:'+str(payload.catalog_id)
    version = [offer['version'] if offer else None]
    if not payload.shortlist_id:
        return source, result, version
    row = conn.execute('SELECT * FROM buyer_match_shortlists WHERE id=?', (payload.shortlist_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Shortlist does not exist')
    shortlist = shortlist_data(conn, row, user)
    if shortlist['stale'] or row['status'] != 'Approved':
        raise HTTPException(409, 'Shortlist must be approved and current')
    candidate_ids = {item['id'] for item in candidates(conn, row['job_id'])
                     if item['offer']['catalog_id'] == payload.catalog_id}
    allocation = next((item for item in shortlist['payload']['allocations'] if item['candidate_id'] in candidate_ids), None)
    try:
        matches = allocation and quantity(payload.quantity, payload.unit) == quantity(
            allocation['quantity'], shortlist['payload']['unit'])
    except ValueError:
        matches = False
    if not matches:
        result['decision'] = 'Block'
        result['findings'].append({'code':'SHORTLIST_ALLOCATION_MISMATCH','outcome':'Block'})
    return 'shortlist:'+str(payload.shortlist_id)+'/'+source, result, [*version, row['version']]


def multi_quote_result(conn, payload, rules, user, at):
    row = conn.execute('SELECT * FROM buyer_match_shortlists WHERE id=?', (payload.shortlist_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Shortlist does not exist')
    plan = shortlist_data(conn, row, user)
    if plan['stale'] or row['status'] != 'Approved':
        raise HTTPException(409, 'Shortlist must be approved and current')
    candidate_offers = {c['id']: c['offer']['catalog_id'] for c in candidates(conn, row['job_id'])}
    expected = {candidate_offers[a['candidate_id']]: a['quantity'] for a in plan['payload']['allocations']}
    lines = sorted(payload.allocations, key=lambda line: line.catalog_id)
    offers = {o['catalog_id']: o for o in inventory.offers(conn, settings(conn), at)}
    results, versions = [], []
    for line in lines:
        offer = offers.get(line.catalog_id)
        result = pricing.evaluate(line, offer, rules, at, apply_margin=False)
        try:
            matches = line.catalog_id in expected and quantity(line.quantity, line.unit) == quantity(
                expected[line.catalog_id], plan['payload']['unit'])
        except ValueError:
            matches = False
        if not matches or line.shortlist_id not in (None, payload.shortlist_id):
            result['findings'].append({'code':'SHORTLIST_ALLOCATION_MISMATCH','outcome':'Block'})
            result['decision'] = 'Block'
        results.append((line.catalog_id, result))
        versions.append([line.catalog_id, offer['version'] if offer else None])
    ids = [line.catalog_id for line in lines]
    findings = []
    if not plan['payload']['complete'] or len(set(ids)) != len(ids) or set(ids) != set(expected):
        findings.append({'code':'INCOMPLETE_OR_DUPLICATE_ALLOCATIONS','outcome':'Block'})
    if len({line.currency for line in lines}) != 1:
        findings.append({'code':'INCONSISTENT_QUOTE_CURRENCY','outcome':'Block'})
    result = pricing.consolidate(results, rules)
    if findings:
        result.update(decision='Block', calculation={}, findings=result['findings'] + findings)
    return 'shortlist:'+str(payload.shortlist_id)+'/allocations', result, [row['version'], versions]


def quote_authorization(conn, row, pricing_policy, guard_policy, user):
    if quote_pilot.enabled():
        return 'Block', 'USE_SCOPED_EXPORT_QUOTE_PILOT'
    rule = guard_policy['payload'].get('quote_authorization') if guard_policy else None
    if rule is None:
        return 'Block', 'COMPLIANCE_POLICY_REQUIRED'
    if rule != 'Allow':
        return 'Block', 'QUOTE_DISABLED_BY_POLICY'
    if not pricing_policy or row['policy_id'] != pricing_policy['id']:
        return 'Block', 'PRICING_POLICY_CHANGED'
    quote = quote_input.validate_json(row['request'])
    if not quote.shortlist_id:
        return 'Block', 'APPROVED_SHORTLIST_REQUIRED'
    try:
        _, current, version = quote_result(conn, quote, pricing_policy, user)
    except HTTPException as exc:
        if exc.status_code not in (404, 409):
            raise
        return 'Block', 'SHORTLIST_UNAVAILABLE_OR_STALE'
    if json.loads(row['result']) != {**current, 'source_version':version}:
        return 'Block', 'PRICING_EVIDENCE_CHANGED'
    if current['decision'] == 'Block':
        return 'Block', 'PRICING_BLOCKED'
    plan = conn.execute('SELECT payload FROM buyer_match_shortlists WHERE id=?', (quote.shortlist_id,)).fetchone()
    payload = json.loads(plan['payload'])
    if not payload['complete'] or (isinstance(quote, pricing.Quote) and len(payload['allocations']) != 1):
        return 'Block', 'COMPLETE_SINGLE_ALLOCATION_REQUIRED'
    review = conn.execute('SELECT action FROM ops_decisions WHERE evaluation_id=?', (row['id'],)).fetchone()
    if review and review['action'] == 'Reject':
        return 'Block', 'PRICING_REVIEW_REJECTED'
    if current['decision'] == 'Needs Review' and not review:
        return 'Needs Review', 'PRICING_REVIEW_REQUIRED'
    return 'Allow', 'QUOTE_AUTHORIZED'


@router.post('/pricing/evaluations/{evaluation_id}/authorize', responses={409: {'model': QuoteAuthorization}})
def authorize_quote(evaluation_id: int, response: Response, user=Depends(admin)) -> QuoteAuthorization:
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute("SELECT * FROM ops_evaluations WHERE id=? AND agent='pricing'", (evaluation_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Pricing evaluation does not exist')
        pricing_policy = policy(conn, 'pricing')
        guard_policy = policy(conn, 'compliance')
        decision, code = quote_authorization(conn, row, pricing_policy, guard_policy, user)
        result = {'decision':decision, 'findings':[{'code':code, 'outcome':decision}]}
        record = persist(conn, 'compliance', guard_policy, 'quote-authorization:'+str(evaluation_id),
                         {'operation':'Authorize Quote', 'pricing_evaluation_id':evaluation_id, 'actor_id':user['id']},
                         result, user['id'], {'pricing_policy_id':pricing_policy['id'] if pricing_policy else None,
                                              'pricing_fingerprint':row['fingerprint']})
    response.status_code = 200 if decision == 'Allow' else 409
    return QuoteAuthorization(evaluation_id=evaluation_id, guard_evaluation_id=record['id'],
                              correlation_id=record['correlation_id'], decision=decision, codes=[code])


@router.post('/pricing/evaluations/{evaluation_id}/bind-draft')
def bind_draft(evaluation_id: int, payload: DraftBinding, user=Depends(admin)):
    from agents.supplier_stock_monitor.drafts import invalidate, read, require_current, snapshot, validate_sendable

    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        draft = read(conn, payload.draft_id)
        require_current(draft, payload.revision)
        validate_sendable(conn, draft)
        entity = draft.get('related_business_entity') or ''
        if entity.startswith('quote:') and entity != 'quote:'+str(evaluation_id):
            raise HTTPException(409, 'Draft declares a different pricing evaluation')
        prior = conn.execute("""SELECT id,request FROM ops_evaluations WHERE source_ref=?
            ORDER BY id DESC LIMIT 1""", ('quote-draft:'+str(payload.draft_id),)).fetchone()
        if prior:
            prior_request = json.loads(prior['request'])
            if prior_request['revision'] == payload.revision and prior_request['pricing_evaluation_id'] != evaluation_id:
                raise HTTPException(409, 'Create a new draft revision before binding a different quote')
        if conn.execute('''SELECT 1 FROM email_send_attempts s JOIN email_approvals a
            ON a.id=s.approval_id WHERE a.draft_id=?''', (payload.draft_id,)).fetchone():
            raise HTTPException(409, 'A submission attempt already exists for this draft')
        row = conn.execute("SELECT * FROM ops_evaluations WHERE id=? AND agent='pricing'", (evaluation_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Pricing evaluation does not exist')
        guard = policy(conn, 'compliance')
        decision, code = quote_authorization(conn, row, policy(conn, 'pricing'), guard, user)
        if decision != 'Allow':
            raise HTTPException(409, code)
        binding = persist(conn, 'compliance', guard, 'quote-draft:'+str(payload.draft_id),
                       {**payload.model_dump(), 'pricing_evaluation_id':evaluation_id,
                        'content_hash':hashlib.sha256(snapshot(draft).encode()).hexdigest()},
                       {'decision':'Allow','findings':[]}, user['id'], row['fingerprint'])
        if not prior or prior['id'] != binding['id']:
            invalidate(conn, payload.draft_id, user['id'], 'Approval Invalidated')
        return binding


def verify_draft_binding(conn, draft_id, revision, content_hash, user, entity=None, *, required=False):
    declared = required or (entity and entity.startswith('quote:'))
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ops_evaluations'").fetchone():
        if declared:
            raise HTTPException(409, 'Quote authorization is unavailable')
        return  # Older standalone draft stores predate Operations bindings.
    binding = conn.execute("""SELECT * FROM ops_evaluations WHERE agent='compliance' AND source_ref=?
        ORDER BY id DESC LIMIT 1""", ('quote-draft:'+str(draft_id),)).fetchone()
    if not binding:
        if declared:
            raise HTTPException(409, 'Bind the pricing evaluation to this draft revision')
        return
    body = json.loads(binding['request'])
    guard = policy(conn, 'compliance')
    if body['revision'] != revision or body['content_hash'] != content_hash or not guard or guard['id'] != binding['policy_id']:
        raise HTTPException(409, 'Quote authorization must be renewed for this draft or policy version')
    row = conn.execute("SELECT * FROM ops_evaluations WHERE id=? AND agent='pricing'",
                       (body['pricing_evaluation_id'],)).fetchone()
    if not row or json.loads(binding['result'])['source_version'] != row['fingerprint']:
        raise HTTPException(409, 'Bound pricing evidence is unavailable')
    decision, code = quote_authorization(conn, row, policy(conn, 'pricing'), guard, user)
    if decision != 'Allow':
        raise HTTPException(409, code)


def enforce_action(conn, operation, resource, actor, version, allowed_roles=None):
    """Run before business writes within the caller's immediate transaction."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ops_policy_versions'").fetchone():
        return
    principal = conn.execute('SELECT role FROM users WHERE id=? AND active=1', (actor,)).fetchone()
    roles = allowed_roles or (('admin', 'sales') if operation == 'buyer_matching' else ('admin',))
    if not principal or principal['role'] not in roles:
        raise HTTPException(403, 'Actor is no longer authorized for this action')
    current = policy(conn, 'compliance')
    decision = current['payload'].get('protected_actions', {}).get(operation) if current else None
    if decision is None:
        return
    evidence = ('compliance', current, 'action:'+operation+':'+str(resource),
                {'operation':operation, 'actor_id':actor},
                {'decision':decision,'findings':[{'code':'CONFIGURED_ACTION_RULE','outcome':decision}]},
                actor, version)
    record = persist(conn, *evidence)
    if decision == 'Allow':
        return
    review = conn.execute('SELECT action FROM ops_decisions WHERE evaluation_id=?', (record['id'],)).fetchone()
    if decision == 'Needs Review' and review and review['action'] == 'Approve':
        return
    # Abort even a composed transaction. Store the denied decision against
    # the policy version observed at the attempted mutation.
    conn.rollback()
    conn.execute('BEGIN IMMEDIATE')
    record = persist(conn, *evidence)
    conn.commit()
    raise HTTPException(409, {'message':'Policy Guard blocked this action' if decision == 'Block' else 'Policy Guard review required',
                              'evaluation_id':record['id'], 'correlation_id':record['correlation_id']})


def enforce_configuration(conn, resource, actor, current, proposed):
    enforce_action(conn, 'agent_configuration', resource, actor,
                   [digest(dict(current) if current else None), digest(proposed)])


@router.post('/compliance/scan')
def scan(user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        current = policy(conn, 'compliance')
        rules = current['payload'] if current else None
        findings = []
        if not rules:
            findings.append({'code':'POLICY_REQUIRED','outcome':'Block'})
        else:
            for offer in inventory.offers(conn, settings(conn)):
                if not offer['verified']:
                    findings.append({'code':'UNVERIFIED_CATALOG','outcome':rules['unverified_catalog'],
                                     'source_ref':'catalog:'+str(offer['catalog_id']), 'reasons':offer['blocked']+offer['uncertain']})
            for row in conn.execute("SELECT id FROM stock_messages WHERE status='Quarantined' ORDER BY id"):
                findings.append({'code':'INBOUND_QUARANTINE','outcome':rules['stock_quarantine'],
                                 'source_ref':'stock-message:'+str(row['id'])})
        priority = {'Allow':0,'Warning':1,'Needs Review':2,'Block':3}
        result = {'decision':max((f['outcome'] for f in findings), default='Allow', key=priority.get), 'findings':findings}
        return persist(conn, 'compliance', current, 'canonical-scan', {}, result, user['id'], None)


@router.post('/{agent}/evaluations/{evaluation_id}/review')
def review(agent: Agent, evaluation_id: int, payload: Review, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM ops_evaluations WHERE id=? AND agent=?', (evaluation_id,agent)).fetchone()
        if not row:
            raise HTTPException(404, 'Evaluation does not exist')
        saved = json.loads(row['result'])
        if row['source_ref'].startswith('quote-authorization:'):
            raise HTTPException(409, 'Resolve the underlying pricing evaluation before retrying authorization')
        if saved['decision'] != 'Needs Review':
            raise HTTPException(409, 'Only evaluations requiring review can receive a decision')
        current = policy(conn, agent)
        if not current or current['id'] != row['policy_id']:
            raise HTTPException(409, 'Policy changed. Run a new evaluation.')
        prior = conn.execute('SELECT * FROM ops_decisions WHERE evaluation_id=?', (evaluation_id,)).fetchone()
        if prior:
            if (prior['action'], prior['reason'], prior['actor_id']) != (payload.action,payload.reason,user['id']):
                raise HTTPException(409, 'A decision is already recorded')
            return dict(prior)
        if agent == 'pricing' and payload.action == 'Approve':
            quote = quote_input.validate_json(row['request'])
            _, result, version = quote_result(conn, quote, current, user)
            if saved != {**result, 'source_version':version}:
                raise HTTPException(409, 'Quote evidence or validity changed. Run a new evaluation.')
            enforce_action(conn, 'pricing_exception', evaluation_id, user['id'], row['fingerprint'])
        conn.execute('INSERT INTO ops_decisions VALUES(?,?,?,?,?)', (evaluation_id,payload.action,payload.reason,user['id'],now()))
        audit(conn, agent, payload.action, user['id'], current['id'], evaluation_id)
        return dict(conn.execute('SELECT * FROM ops_decisions WHERE evaluation_id=?', (evaluation_id,)).fetchone())
