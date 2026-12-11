import asyncio,contextlib,contextvars,json,logging
from fastapi import HTTPException
from core.roles import BUYER_MATCH_ROLES
from langgraph.graph import StateGraph,START,END
from .storage import connection,settings,now,digest,dump,audit,event
from . import inventory,requirements,engine,ai

_shared_state=contextvars.ContextVar('buyer_match_shared_state',default=None)
@contextlib.contextmanager
def shared_inventory():
    """Inside this block every get_job call without its own state shares one inventory read. Use it only around read-only
    views that call get_job many times (for example a list of quotes). Do not write inventory data inside the block."""
    token=_shared_state.set({})
    try:yield
    finally:_shared_state.reset(token)

def current_state(c):
    """What every job is compared with: the inventory version and the policy digest right now. Costs one full inventory read."""
    config=settings(c);offers=inventory.offers(c,config)
    return {'version':inventory.version(offers),'policy':digest(config.model_dump(mode='json')),'offers':offers}

def get_job(c,id,u,state=None):
    """state is an optional dict shared by all get_job calls of one request. The first call fills it, so listing N jobs reads
    the inventory once, not N times. Without it each call reads the inventory itself, as before."""
    row=c.execute('SELECT * FROM buyer_match_jobs WHERE id=?',(id,)).fetchone()
    if not row:raise HTTPException(404,'Match job not found')
    d=dict(row);r=requirements.get(c,d['requirement_id'],u);d['requirement']=r;d['snapshot']=json.loads(d['snapshot']);d['policy']=json.loads(d['policy']);d['result']=json.loads(d['result']) if d['result'] else None
    if state is None:state=_shared_state.get()
    if state is None:state={}
    if not state:state.update(current_state(c))
    d['stale']=r['stale'] or r['status']!='Approved' or state['version']!=d['inventory_version'] or digest(d['policy'])!=state['policy']
    d['invalidation']=dict(c.execute('SELECT * FROM buyer_match_invalidations WHERE job_id=?',(id,)).fetchone() or {})
    d['needs_clarification']=bool(c.execute("SELECT 1 FROM buyer_match_decisions WHERE job_id=? AND action='Needs Clarification' LIMIT 1",(id,)).fetchone())
    d['stale']=d['stale'] or bool(d['invalidation']) or r['review_version']!=d['snapshot'].get('review_version',0);return d

def enqueue(id,u,use_ai=False):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');r=requirements.get(c,id,u);config=settings(c)
        if r['stale'] or r['status']!='Approved':raise HTTPException(409,'A current approved requirement is required')
        offers=inventory.offers(c,config);version=inventory.version(offers);policy=config.model_dump(mode='json')
        key=digest({'requirement':r['id'],'version':r['source_version'],'review':r['review_version'],'inventory':version,'policy':policy})
        existing=c.execute('SELECT * FROM buyer_match_jobs WHERE fingerprint=?',(key,)).fetchone()
        if existing:return dict(existing)
        if c.execute("SELECT count(*) FROM buyer_match_jobs WHERE status IN ('Queued','Running')").fetchone()[0]>=10:raise HTTPException(429,'Matching queue is full; retry after current work completes')
        from agents.operations.api import enforce_action
        enforce_action(c, 'buyer_matching', id, u['id'], [key, use_ai], allowed_roles=BUYER_MATCH_ROLES)
        id=c.execute('INSERT INTO buyer_match_jobs(requirement_id,fingerprint,snapshot,inventory_version,policy,use_ai,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?)',(id,key,dump(r),version,dump(policy),int(use_ai),u['id'],now())).lastrowid
        audit(c,u['id'],'Matching requested',id,{'requirement_id':r['id']});event(c,'match.requested',id,{'requirement_id':r['id']},u['id'])
        return dict(c.execute('SELECT * FROM buyer_match_jobs WHERE id=?',(id,)).fetchone())

def progress(job,stage):
    with connection() as c:c.execute('UPDATE buyer_match_jobs SET stage=? WHERE id=?',(stage,job))

async def execute(job,r,offers,config,use_ai):
    def retrieve(state):
        progress(job,'Retrieve verified catalog inventory / apply hard constraints')
        evaluated=[]
        # Prioritize verified offers before applying a bounded evaluation limit.
        ordered=sorted(offers,key=lambda o:(not o['verified'],o['catalog_id']))[:config.candidate_limit]
        for o in ordered:
            try:evaluated.append(engine.evaluate(r['normalized'],o,config))
            except ValueError as e:evaluated.append({'offer':o,'status':'Unknown','score':'0','failed_constraints':[],'uncertain_fields':[str(e)],'checks':[],'ranking_reasons':[],'rule_version':config.rule_version,'coverage':'0','quantity':None,'moq':None,'unit':r['normalized']['unit'],'unit_price':None,'price_comparable':False,'price_comparison':'Not comparable','retrieval_similarity':0,'explanation':[str(e)],'recommended_actions':['Review invalid supplier data']})
        return {'candidates':engine.rank(evaluated,config)}
    async def explain(state):
        progress(job,'Rank / identify partial sourcing / explain')
        return {**state,'ai':await asyncio.to_thread(ai.explain,job,state['candidates'],use_ai)}
    graph=StateGraph(dict);graph.add_node('constraints',retrieve);graph.add_node('explain',explain);graph.add_edge(START,'constraints');graph.add_edge('constraints','explain');graph.add_edge('explain',END)
    return await graph.compile().ainvoke({})

def run(id):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM buyer_match_jobs WHERE id=?',(id,)).fetchone()
        if not row or row['status']!='Queued' or c.execute("SELECT 1 FROM buyer_match_jobs WHERE status='Running'").fetchone():return
        job=dict(row)
        if not c.execute("UPDATE buyer_match_jobs SET status='Running',stage='Validate requirement source / normalize',attempt=attempt+1 WHERE id=? AND status='Queued'",(id,)).rowcount:return
    try:
        from .models import Settings
        from agents.operations.api import enforce_action
        config=Settings.model_validate_json(job['policy'])
        guard_version = ['retry', id, job['attempt']] if job['attempt'] else [job['fingerprint'], bool(job['use_ai'])]
        with connection() as c:
            c.execute('BEGIN IMMEDIATE')
            actor = c.execute('SELECT id,role FROM users WHERE id=? AND active=1', (job['actor_id'],)).fetchone()
            if not actor or actor['role'] not in BUYER_MATCH_ROLES:
                raise ValueError('Matching actor is no longer authorized')
            u = dict(actor)
            enforce_action(c, 'buyer_matching', job['requirement_id'], u['id'], guard_version, allowed_roles=BUYER_MATCH_ROLES)
            r=requirements.get(c,job['requirement_id'],u);offers=inventory.offers(c,config)
            if r['stale'] or r['status']!='Approved' or inventory.version(offers)!=job['inventory_version']:raise ValueError('Source or inventory changed; run matching with current versions')
        result=asyncio.run(asyncio.wait_for(execute(id,r,offers,config,bool(job['use_ai'])),config.job_timeout))
        with connection() as c:
            c.execute('BEGIN IMMEDIATE')
            actor = c.execute('SELECT role FROM users WHERE id=? AND active=1', (u['id'],)).fetchone()
            if not actor or actor['role'] != u['role']:
                raise ValueError('Matching actor permissions changed during processing')
            enforce_action(c, 'buyer_matching', job['requirement_id'], u['id'], guard_version, allowed_roles=BUYER_MATCH_ROLES)
            if get_job(c,id,u)['stale']:raise ValueError('Requirement, policy or inventory changed during matching')
            for candidate in result['candidates']:
                c.execute('INSERT INTO buyer_match_candidates(job_id,catalog_id,offer_version,payload) VALUES(?,?,?,?)',(id,candidate['offer']['catalog_id'],candidate['offer']['version'],dump(candidate)))
            code='NO_VERIFIED_INVENTORY' if not any(o['verified'] for o in offers) else 'MATCHES_FOUND' if any(d['status'] in engine.COMPATIBLE for d in result['candidates']) else 'NO_COMPATIBLE_MATCH'
            result.update(code=code,inventory_count=len(offers),evaluated=len(result['candidates']),truncated=len(offers)>config.candidate_limit)
            result.pop('candidates',None)
            c.execute("UPDATE buyer_match_jobs SET status='Completed',stage='Awaiting human sourcing review',result=?,ai_status=?,finished_at=? WHERE id=?",(dump(result),result['ai']['status'],now(),id));audit(c,job['actor_id'],'Matching completed',id,{'code':code})
    except Exception as exc:
        with connection() as c:c.execute("UPDATE buyer_match_jobs SET status='Failed',stage='Failed',error=?,finished_at=? WHERE id=?",(str(exc)[:1000] or type(exc).__name__,now(),id));audit(c,job['actor_id'],'Matching failed',id,{'error':str(exc)[:1000]})

def recover():
    with connection() as c:
        for r in c.execute("SELECT id FROM buyer_match_jobs WHERE status='Running'").fetchall():
            c.execute("UPDATE buyer_match_jobs SET status='Failed',stage='Interrupted',error='Backend restarted; explicit retry required',finished_at=? WHERE id=?",(now(),r['id']));audit(c,None,'Matching restart recovery',r['id'])

def synchronize():
    # Events trigger invalidation only, never automatic matching or commercial action.
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        rows=c.execute("SELECT * FROM buyer_match_jobs WHERE status='Completed' AND id NOT IN (SELECT job_id FROM buyer_match_invalidations) ORDER BY id DESC").fetchall()
        state={}  # one inventory read for the whole pass
        for row in rows:
            try:stale=get_job(c,row['id'],{'id':row['actor_id'],'role':'admin'},state)['stale']
            except (HTTPException,ValueError):stale=True
            if stale:
                reason='Requirement, supplier offer, stock confirmation or matching policy changed'
                c.execute('INSERT OR IGNORE INTO buyer_match_invalidations(job_id,reason,created_at) VALUES(?,?,?)',(row['id'],reason,now()));audit(c,None,'Match invalidated',row['id'],{'reason':reason});event(c,'match.invalidated',row['id'],{'reason':reason},None)
        c.execute('UPDATE buyer_match_events SET processed=1 WHERE processed=0')

async def worker():
    while True:
        try:
            with connection() as c:
                job=c.execute("SELECT id FROM buyer_match_jobs WHERE status='Queued' ORDER BY id LIMIT 1").fetchone()
                pending=c.execute('SELECT 1 FROM buyer_match_events WHERE processed=0 LIMIT 1').fetchone()
            if pending:await asyncio.to_thread(synchronize)
            if job:await asyncio.to_thread(run,job['id'])
        except asyncio.CancelledError:raise
        except Exception:logging.getLogger(__name__).exception('Buyer Matching worker failed')
        await asyncio.sleep(5)
