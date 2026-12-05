import json
from decimal import Decimal
from typing import Literal,Optional
from uuid import uuid4
from fastapi import APIRouter,Depends,BackgroundTasks,Cookie,HTTPException,Query,Request
from pydantic import Field
from agents.buyer_intent.api import admin
from agents.supplier_discovery.api import require_console
from core.roles import BUYER_MATCH_ROLES
from .models import Strict,Requirement,Run,Reason,Decision,Selection,Settings
from .storage import connection,settings as config,now,digest,dump,audit
from . import requirements,inventory,service,engine,ai

def user(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, BUYER_MATCH_ROLES)


router=APIRouter(prefix='/api/v1/buyer-matching',dependencies=[Depends(user)])
class Import(Strict):
    source_type:Literal['rfq','intent','enquiry']
    source_id:str=Field(min_length=1,max_length=200)
class RequirementReview(Reason):
    action:Literal['Approve','Reject']
    version:int=Field(ge=0)
class Revision(Reason):
    quantity:Decimal=Field(gt=0,le=1000000000)
    delivery_location:Optional[str]=Field(None,max_length=300)
    delivery_date:Optional[str]=None
class CandidateDecision(Reason):
    action:Literal['Reject','Reconfirm Stock']
    version:int=Field(ge=0)
def current(c,id,u):
    job=service.get_job(c,id,u)
    if job['status']!='Completed' or job['stale']:raise HTTPException(409,'Match is incomplete or stale; run matching with current sources')
    if job['needs_clarification']:raise HTTPException(409,'Clarification is unresolved; correct and review the source, then prepare and match its new version')
    return job
def visible_requirements(c,u):
    out=[]
    for row in c.execute('SELECT id FROM buyer_match_requirements ORDER BY id DESC'):
        try:out.append(requirements.get(c,row['id'],u))
        except (HTTPException,ValueError):continue
    return out
def visible_jobs(c,u,state=None):
    out=[];state={} if state is None else state
    for row in c.execute('SELECT id FROM buyer_match_jobs ORDER BY id DESC'):
        try:out.append(service.get_job(c,row['id'],u,state))
        except (HTTPException,ValueError):continue
    return out
def candidates(c,id):
    out=[]
    for row in c.execute('SELECT * FROM buyer_match_candidates WHERE job_id=?',(id,)):
        d={'id':row['id'],'job_id':id,**json.loads(row['payload'])};last=c.execute('SELECT * FROM buyer_match_decisions WHERE candidate_id=? ORDER BY id DESC LIMIT 1',(row['id'],)).fetchone()
        d['decision']=dict(last) if last else None;d['review_version']=last['id'] if last else 0;out.append(d)
    return sorted(out,key=lambda d:(d['status'] not in engine.COMPATIBLE,-engine.number(d['score'])))
def sales_candidate(candidate):
    offer_fields = ('catalog_id', 'supplier', 'product', 'material', 'grade', 'gsm', 'dimensions_mm',
                    'quantity', 'unit', 'moq', 'lead_days', 'valid_until', 'freshness', 'verified')
    def technical(text):
        return not any(word in text.lower() for word in ('price', 'currency', 'freight', 'budget'))
    result = {**candidate, 'offer': {key: candidate['offer'].get(key) for key in offer_fields},
              'unit_price': None, 'price_comparable': False, 'price_comparison': 'Finance review required'}
    for key in ('checks', 'failed_constraints', 'uncertain_fields', 'explanation', 'recommended_actions'):
        result[key] = [line for line in candidate.get(key, []) if technical(str(line))]
    result['ranking_reasons'] = [factor for factor in candidate['ranking_reasons'] if technical(factor['reason'])]
    result['score'] = str(min(Decimal(100), sum(engine.number(factor['points']) for factor in result['ranking_reasons'])))
    return result


def visible_job_data(job, actor):
    if actor['role'] == 'admin':
        return job
    result = job.get('result') or {}
    return {**job, 'result': {key: result[key] for key in ('code', 'inventory_count', 'evaluated', 'truncated') if key in result},
            'error': 'Matching did not complete' if job.get('error') else None}


def shortlist_data(c,row,u,state=None):
    d=dict(row);job=service.get_job(c,row['job_id'],u,state);d['payload']=json.loads(d['payload']);d['stale']=job['stale'] or job['needs_clarification'];d['buyer_name']=job['requirement']['buyer_name']
    d['delivery_location'] = job['requirement']['payload'].get('delivery_location')
    ids=[a['candidate_id'] for a in d['payload']['allocations']]
    cands=candidates(c,row['job_id'])
    d['stale']=d['stale'] or any(x['id'] in ids and x['decision'] and x['decision']['action'] in ('Reject','Reconfirm Stock') for x in cands)
    names={x['id']:x['offer'] for x in cands}  # readable names for the allocation table
    d['allocation_rows']=[{'candidate_id':a['candidate_id'],'quantity':a['quantity'],'supplier':names.get(a['candidate_id'],{}).get('supplier'),'product':names.get(a['candidate_id'],{}).get('product')} for a in d['payload']['allocations']]
    d['history']=[dict(r) for r in c.execute('SELECT * FROM buyer_match_decisions WHERE shortlist_id=? ORDER BY id DESC',(row['id'],))];return d

@router.get('/summary')
def summary(u=Depends(user)):
    with connection() as c:
        state={};jobs=visible_jobs(c,u,state);reqs=visible_requirements(c,u);fresh=[j for j in jobs if j['status']=='Completed' and not j['stale'] and not j['needs_clarification']]
        cs=[d for j in fresh for d in candidates(c,j['id'])];sl=[]
        for r in c.execute('SELECT * FROM buyer_match_shortlists'):
            try:sl.append(shortlist_data(c,r,u,state))
            except HTTPException:continue
        unmatched_reviews=sum(not any(s['job_id']==j['id'] and not s['stale'] and s['status'] in ('Approved','Pending Review') for s in sl) for j in fresh)
        return {'requirements_awaiting':sum(r['status']=='Approved' and not r['stale'] and not any(j['requirement_id']==r['id'] for j in fresh) for r in reqs),'jobs_completed':sum(j['status']=='Completed' for j in jobs),'eligible_matches':sum(d['status'] in engine.COMPATIBLE for d in cs),'partial_matches':sum(d['status']=='Partial Quantity' for d in cs),'needs_clarification':sum(d['status'] in ('Requires Clarification','Requires Stock Reconfirmation','Unknown') for d in cs),'pending_reviews':unmatched_reviews+sum(s['status']=='Pending Review' and not s['stale'] for s in sl),'approved_shortlists':sum(s['status']=='Approved' and not s['stale'] for s in sl),'inventory':inventory.status(c,config(c),state.get('offers')),'provider':{'configured':ai.configured(),'authorized':ai.authorized()},'permissions':{'admin':u['role']=='admin'}}
@router.get('/sources')
def sources(u=Depends(user)):
    with connection() as c:return {'items':requirements.available(c,u),'buyers':[dict(b) for b in c.execute("SELECT id,name,am_user_id FROM buyers WHERE is_demo=0 AND status!='blocked'") if u['role']=='admin' or b['am_user_id']==u['id']]}
@router.post('/requirements/import')
def import_source(p:Import,u=Depends(user)):
    with connection() as c:
        try:version,items=requirements.source(c,p.source_type,p.source_id,u)
        except (ValueError,TypeError) as e:raise HTTPException(422,'Source requirements need correction: '+str(e)[:600])
        return {'items':[requirements.save(c,r,p.source_type,p.source_id,key,version,u,p.source_type in ('rfq','intent')) for key,r in items]}
@router.post('/requirements/manual')
def manual(p:Requirement,u=Depends(admin)):
    with connection() as c:return requirements.save(c,p,'manual',str(uuid4()),'0',digest(p.model_dump(mode='json')),u)
@router.get('/requirements')
def list_requirements(page:int=Query(1,ge=1),q:str=Query('',max_length=200),u=Depends(user)):
    with connection() as c:data=visible_requirements(c,u)
    data=[r for r in data if q.casefold() in (r['buyer_name']+' '+r['payload']['product']).casefold()];return {'items':data[(page-1)*20:page*20],'total':len(data),'page':page}
@router.post('/requirements/{id}/review')
def review_requirement(id:int,p:RequirementReview,u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');r=requirements.get(c,id,u)
        if r['stale'] or r['review_version']!=p.version:raise HTTPException(409,'Requirement changed; refresh or reimport the source')
        from agents.operations.api import enforce_action
        enforce_action(c, 'buyer_requirement_approval', id, u['id'], [r['source_version'], p.version, p.action])
        c.execute('UPDATE buyer_match_requirements SET status=? WHERE id=?',('Approved' if p.action=='Approve' else 'Rejected',id));c.execute('INSERT INTO buyer_match_requirement_reviews(requirement_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?)',(id,p.action,p.reason,u['id'],now()));audit(c,u['id'],'Requirement '+p.action,id,{'reason':p.reason})
    return {'status':p.action}
@router.post('/requirements/{id}/revise')
def revise_requirement(id:int,p:Revision,u=Depends(admin)):
    """Corrects quantity, delivery place or delivery date. Makes a NEW requirement that needs review again; the old one is closed, with an audit trail."""
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');old=requirements.get(c,id,u)
        if old['status']=='Rejected':raise HTTPException(409,'This requirement is already closed')
        data={**old['payload'],'quantity':p.quantity,'delivery_location':p.delivery_location,'delivery_date':p.delivery_date}
        req=Requirement(**data)
        new=requirements.save(c,req,'manual','revision-of-'+str(id)+'-'+uuid4().hex[:8],'0',digest(req.model_dump(mode='json')),u)
        c.execute('UPDATE buyer_match_requirements SET status=? WHERE id=?',('Rejected',id))
        c.execute('INSERT INTO buyer_match_requirement_reviews(requirement_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?)',(id,'Reject','Replaced by revision #'+str(new['id'])+': '+p.reason,u['id'],now()))
        audit(c,u['id'],'Requirement revised',id,{'new_requirement_id':new['id'],'reason':p.reason})
        return {'status':'Revised','requirement_id':new['id'],'message':'A new revision was created and needs review again.'}
@router.post('/run',status_code=202)
def run(p:Run,background:BackgroundTasks,u=Depends(user)):
    if u['role']=='supplier_manager' and p.use_ai:raise HTTPException(403,'Supplier Managers use deterministic matching')
    with connection() as c:
        for id in p.requirement_ids:
            r=requirements.get(c,id,u)
            if r['stale'] or r['status']!='Approved':raise HTTPException(409,'Select approved current requirements')
    jobs=[service.enqueue(id,u,p.use_ai) for id in set(p.requirement_ids)]
    for j in jobs:
        if j['status']=='Queued':background.add_task(service.run,j['id'])
    return {'jobs':[{'id':j['id'],'status':j['status']} for j in jobs]}
@router.get('/jobs')
def jobs(page:int=Query(1,ge=1),u=Depends(user)):
    with connection() as c:data=visible_jobs(c,u)
    return {'items':[visible_job_data(d,u) for d in data[(page-1)*20:page*20]],'total':len(data)}
@router.get('/jobs/{id}')
def job(id:int,u=Depends(user)):
    with connection() as c:
        d=visible_job_data(service.get_job(c,id,u),u)
        rows=candidates(c,id)
        if u['role']!='admin':
            rows=sorted((sales_candidate(candidate) for candidate in rows),
                        key=lambda candidate: (-engine.number(candidate['score']), candidate['id']))
        d['candidates']=rows
        d['decisions']=[dict(r) for r in c.execute('SELECT * FROM buyer_match_decisions WHERE job_id=? ORDER BY id DESC',(id,))]
        return d
@router.post('/jobs/{id}/retry')
def retry(id:int,background:BackgroundTasks,u=Depends(user)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');d=service.get_job(c,id,u)
        if d['status']!='Failed' or d['attempt']>=2 or d['stale']:raise HTTPException(409,'Only a current failed job with fewer than two attempts may retry')
        from agents.operations.api import enforce_action
        enforce_action(c, 'buyer_matching', d['requirement_id'], u['id'], ['retry', id, d['attempt']], allowed_roles=BUYER_MATCH_ROLES)
        actor_id = u['id'] if u['role']=='supplier_manager' else d['actor_id']
        c.execute("UPDATE buyer_match_jobs SET status='Queued',error=NULL,use_ai=0,actor_id=? WHERE id=?",(actor_id,id));audit(c,u['id'],'Matching retry requested',id)
    background.add_task(service.run,id);return {'status':'Queued'}
@router.get('/inventory')
def inventory_status(u=Depends(user)):
    with connection() as c:return {'status':inventory.status(c,config(c)),'offers':inventory.offers(c,config(c)) if u['role']=='admin' else []}
@router.post('/candidates/{id}/review')
def review_candidate(id:int,p:CandidateDecision,u=Depends(user)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT job_id FROM buyer_match_candidates WHERE id=?',(id,)).fetchone()
        if not row:raise HTTPException(404,'Candidate not found')
        job=current(c,row['job_id'],u);cand=next(d for d in candidates(c,row['job_id']) if d['id']==id)
        if cand['review_version']!=p.version:raise HTTPException(409,'Candidate decision changed')
        c.execute('INSERT INTO buyer_match_decisions(job_id,candidate_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?,?)',(job['id'],id,p.action,p.reason,u['id'],now()));audit(c,u['id'],'Candidate '+p.action,job['id'],{'candidate_id':id,'reason':p.reason,'communication_sent':False})
    return {'status':p.action,'message':'Internal review recorded; no supplier communication sent'}
@router.post('/jobs/{id}/clarification')
def clarify(id:int,p:Reason,u=Depends(user)):
    with connection() as c:
        job=current(c,id,u)
        c.execute('INSERT INTO buyer_match_decisions(job_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?)',(id,'Needs Clarification',p.reason,u['id'],now()));audit(c,u['id'],'Matching clarification requested',id,{'reason':p.reason})
    return {'status':'Needs Clarification','message':'Internal clarification recorded; use RFQ Triage for lifecycle changes and reviewable drafts. No message sent.'}
@router.post('/shortlists')
def save_shortlist(p:Selection,u=Depends(user)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');job=current(c,p.job_id,u);all_candidates=candidates(c,p.job_id)
        selected=[d for d in all_candidates if d['id'] in p.candidate_ids]
        if len(selected)!=len(p.candidate_ids) or any(d['decision'] and d['decision']['action'] in ('Reject','Reconfirm Stock') for d in selected):raise HTTPException(422,'Select distinct eligible candidates from this job without unresolved rejection/reconfirmation')
        try:plan=engine.allocate(job['requirement']['normalized'],selected)
        except ValueError as e:raise HTTPException(422,str(e))
        key=digest({'job':p.job_id,'plan':plan.model_dump(mode='json')})
        inserted = c.execute(
            """INSERT INTO buyer_match_shortlists(job_id,payload,created_by,created_at,fingerprint)
               VALUES(?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
            (p.job_id, plan.model_dump_json(), u['id'], now(), key),
        )
        row = c.execute('SELECT * FROM buyer_match_shortlists WHERE fingerprint=?', (key,)).fetchone()
        if inserted.rowcount:
            audit(c,u['id'],'Sourcing proposal saved',p.job_id,{'shortlist_id':row['id'],'reason':p.reason,'reserved':False})
        return shortlist_data(c,row,u)
@router.get('/shortlists')
def shortlists(u=Depends(user)):
    out=[];state={}
    with connection() as c:
        for row in c.execute('SELECT * FROM buyer_match_shortlists ORDER BY id DESC'):
            try:out.append(shortlist_data(c,row,u,state))
            except HTTPException:continue
    return {'items':out}
@router.post('/shortlists/{id}/review')
def review_shortlist(id:int,p:Decision,u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM buyer_match_shortlists WHERE id=?',(id,)).fetchone()
        if not row:raise HTTPException(404,'Shortlist not found')
        d=shortlist_data(c,row,u);j=current(c,row['job_id'],u)
        if p.action not in ('Approve','Reject'):raise HTTPException(422,'Approve or reject the shortlist')
        if row['version']!=p.version:raise HTTPException(409,'Shortlist changed; refresh')
        selected=[d for d in candidates(c,j['id']) if d['id'] in [a['candidate_id'] for a in json.loads(row['payload'])['allocations']]]
        if p.action=='Approve':
            if not config(c).ranking_approved:raise HTTPException(409,'Admin must review and approve ranking policy in Settings first')
            if any(d['decision'] and d['decision']['action'] in ('Reject','Reconfirm Stock') for d in selected):raise HTTPException(409,'Candidate requires review/reconfirmation')
            try:engine.allocate(j['requirement']['normalized'],selected)
            except ValueError as e:raise HTTPException(409,str(e))
        from agents.operations.api import enforce_action
        enforce_action(c, 'shortlist_approval', id, u['id'], [p.version, p.action])
        c.execute('UPDATE buyer_match_shortlists SET status=?,version=version+1 WHERE id=?',('Approved' if p.action=='Approve' else 'Rejected',id));c.execute('INSERT INTO buyer_match_decisions(job_id,shortlist_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?,?)',(j['id'],id,p.action,p.reason,u['id'],now()));audit(c,u['id'],'Shortlist '+p.action,j['id'],{'shortlist_id':id,'reason':p.reason,'reserved':False,'quotation_created':False})
        return shortlist_data(c,c.execute('SELECT * FROM buyer_match_shortlists WHERE id=?',(id,)).fetchone(),u)
@router.get('/activity')
def activity(u=Depends(user)):
    with connection() as c:return {'items':[dict(r) for r in c.execute("SELECT * FROM buyer_audit_log WHERE aggregate_type='buyer_matching' ORDER BY id DESC LIMIT 200") if u['role']=='admin' or r['actor_id']==u['id']]}
@router.get('/settings')
def settings(u=Depends(user)):
    with connection() as c:return {'settings':config(c),'configure':u['role']=='admin','ai_configured':ai.configured(),'ai_authorized':ai.authorized(),'rule_note':'Exact constraints and explicit tolerances only. Default ranking is a proposal until Admin acknowledges it. No FX, margins, freight estimates or stock reservations.'}
@router.post('/settings')
def save_settings(p:Settings,u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        from agents.operations.api import enforce_configuration
        enforce_configuration(c, 'buyer-matching', u['id'], c.execute('SELECT * FROM buyer_match_settings').fetchone(), p.model_dump(mode='json'))
        c.execute('UPDATE buyer_match_settings SET payload=?',(p.model_dump_json(),));audit(c,u['id'],'Matching settings saved',None,p.model_dump(mode='json'))
    return settings(u)

from . import sourcing
router.include_router(sourcing.router)
