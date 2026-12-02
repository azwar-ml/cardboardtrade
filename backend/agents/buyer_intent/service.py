import asyncio,datetime as dt,hashlib,json,logging
from uuid import uuid4
from fastapi import HTTPException
from langgraph.graph import StateGraph,START,END
from buyer_foundation.events import BuyerWorkflowEvent,BuyerEventType
from .storage import connection,now,settings,audit
from .sources import load,eligible,buyer_access,LOOKUPS
from .models import Source,Assessment,Handoff
from .models import Settings
from .rules import analyze
from . import ai

def emit(c,event_type,source,key,payload,actor=None):
    event=BuyerWorkflowEvent(event_type=event_type,aggregate_type=source.source_type,aggregate_id=source.source_id,idempotency_key=key,actor_id=actor,payload=payload)
    c.execute('INSERT OR IGNORE INTO buyer_workflow_events(event_id,event_type,aggregate_type,aggregate_id,idempotency_key,occurred_at,actor_id,payload,requires_review) VALUES(?,?,?,?,?,?,?,?,1)',(event.event_id,event.event_type.value,event.aggregate_type,event.aggregate_id,event.idempotency_key,event.occurred_at.isoformat(),actor,json.dumps(payload)))
    return c.execute('SELECT event_id FROM buyer_workflow_events WHERE idempotency_key=?',(key,)).fetchone()[0]

def enqueue(kind,identifier,user,use_ai=False,*,reviewed_rfq_only=False):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');source=load(c,kind,identifier,user);config=settings(c);limit=config.analysis_limit;policy=hashlib.sha256(config.model_dump_json().encode()).hexdigest()
        if reviewed_rfq_only and (kind!='rfq' or not source.buyer_id or source.review_status!='Approved source requirements'):
            raise HTTPException(409,'Link the RFQ to an existing buyer and approve its active requirement sets in RFQ Triage')
        existing=c.execute('SELECT * FROM buyer_intent_jobs WHERE source_type=? AND source_id=? AND source_version=? AND policy_version=?',(kind,identifier,source.source_version,policy)).fetchone()
        if existing:
            if reviewed_rfq_only and existing['status']=='Queued' and existing['use_ai']:
                raise HTTPException(409,'A provider-enabled job is already queued. Review it in Buyer Intent Signals.')
            return dict(existing)
        if c.execute("SELECT count(*) FROM buyer_intent_jobs WHERE status IN ('Queued','Running')").fetchone()[0]>=limit:raise HTTPException(429,'Intent queue limit reached; wait for current jobs')
        key='intent-input:'+kind+':'+identifier+':'+source.source_version+':'+policy
        event_id=emit(c,BuyerEventType.RFQ_UPDATED if kind=='rfq' else BuyerEventType.BUYER_REPLY_RECORDED if kind=='buyer_reply' else BuyerEventType.ENQUIRY_UPDATED,source,key,{'source_version':source.source_version,'policy_version':policy,'trigger':'Authorized source analysis'},user['id'])
        job=c.execute('INSERT INTO buyer_intent_jobs(event_id,source_type,source_id,source_version,snapshot,policy_version,policy,actor_id,use_ai,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(event_id,kind,identifier,source.source_version,source.model_dump_json(),policy,config.model_dump_json(),user['id'],int(use_ai),now())).lastrowid
        audit(c,user['id'],'Intent analysis queued',job,{'source_type':kind,'source_id':identifier,'source_version':source.source_version})
        return dict(c.execute('SELECT * FROM buyer_intent_jobs WHERE id=?',(job,)).fetchone())

def stale(c,row,user):
    try:return load(c,row['source_type'],row['source_id'],user).source_version!=row['source_version'] or hashlib.sha256(settings(c).model_dump_json().encode()).hexdigest()!=row['policy_version']
    except HTTPException:return True

def reviewed(c,id):
    row=c.execute("SELECT * FROM buyer_intent_reviews WHERE assessment_id=? AND action IN ('Approved','Rejected','Reopened') ORDER BY id DESC LIMIT 1",(id,)).fetchone()
    return row['action'] if row and row['action']!='Reopened' else 'Pending Review'

def describe(c,row,user):
    if not buyer_access(c,row['buyer_id'],user):raise HTTPException(403,'Assessment belongs to another account')
    data=dict(row);data['payload']=json.loads(data['payload']);data['source_snapshot']=json.loads(data['source_snapshot']);data['priority_rationale']=json.loads(data['priority_rationale']);data['review_status']=reviewed(c,row['id']);data['stale']=stale(c,row,user)
    override=c.execute("SELECT priority_override FROM buyer_intent_reviews WHERE assessment_id=? AND action='Priority override' ORDER BY id DESC LIMIT 1",(row['id'],)).fetchone()
    data['effective_priority']=override[0] if override else data['priority'];return data

def progress(job,name):
    with connection() as c:c.execute('UPDATE buyer_intent_jobs SET stage=? WHERE id=?',(name,job))

async def graph_analysis(job,source,config,use_ai):
    async def extract(state):
        progress(job,'Extract explicit requirements / classify')
        result=analyze(source,config)
        progress(job,'Validate evidence / evaluate operational priority')
        enriched=await asyncio.to_thread(ai.enrich,job,source,result[0],use_ai)
        return {'result':(enriched,*result[1:])}
    graph=StateGraph(dict);graph.add_node('intent',extract);graph.add_edge(START,'intent');graph.add_edge('intent',END)
    return (await graph.compile().ainvoke({}))['result']

def run(job_id):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');job=c.execute('SELECT * FROM buyer_intent_jobs WHERE id=?',(job_id,)).fetchone()
        if not job or job['status']!='Queued':return
        if c.execute("SELECT 1 FROM buyer_intent_jobs WHERE status='Running'").fetchone():return
        if not c.execute("UPDATE buyer_intent_jobs SET status='Running',stage='Validate source / load buyer context',attempt=attempt+1 WHERE id=? AND status='Queued'",(job_id,)).rowcount:return
        config=Settings.model_validate_json(job['policy']);source=Source.model_validate_json(job['snapshot'])
    try:
        result,priority,rationale,completeness,opportunity=asyncio.run(asyncio.wait_for(graph_analysis(job_id,source,config,bool(job['use_ai'])),timeout=config.job_timeout_seconds))
        progress(job_id,'Detect changes / generate follow-up recommendations')
        with connection() as c:
            c.execute('BEGIN IMMEDIATE')
            current=load(c,source.source_type,source.source_id,{'id':job['actor_id'],'role':'admin'})
            if current.source_version!=source.source_version:raise ValueError('Source changed during analysis; enqueue current version')
            previous=c.execute('SELECT * FROM buyer_intent_assessments WHERE source_type=? AND source_id=? ORDER BY id DESC LIMIT 1',(source.source_type,source.source_id)).fetchone()
            id=c.execute('INSERT INTO buyer_intent_assessments(job_id,buyer_id,source_type,source_id,source_version,source_snapshot,payload,policy_version,priority,priority_rationale,completeness,opportunity,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(job_id,source.buyer_id,source.source_type,source.source_id,source.source_version,source.model_dump_json(),result.model_dump_json(),job['policy_version'],priority,json.dumps(rationale),completeness,int(opportunity),now())).lastrowid
            if previous:
                def values(items):
                    grouped={}
                    for r in items:
                        value={'value':str(r['value']) if r['value'] is not None else None,'unit':r['unit']}
                        if value not in grouped.setdefault(r['field'],[]):grouped[r['field']].append(value)
                    return {k:sorted(v,key=lambda item:json.dumps(item,sort_keys=True)) for k,v in grouped.items()}
                old=json.loads(previous['payload']);before=values(old['extracted_requirements']);after=values([r.model_dump(mode='json') for r in result.extracted_requirements])
                before['lifecycle']=json.loads(previous['source_snapshot']).get('lifecycle');after['lifecycle']=source.lifecycle
                for field in sorted(set(before)|set(after)):
                    if before.get(field)!=after.get(field):c.execute('INSERT INTO buyer_intent_changes(assessment_id,previous_id,field,previous_value,new_value,evidence,created_at) VALUES(?,?,?,?,?,?,?)',(id,previous['id'],field,json.dumps(before.get(field)),json.dumps(after.get(field)),json.dumps([e.model_dump(mode='json') for e in result.evidence_references]),now()))
            for index,action in enumerate(result.recommended_actions):c.execute('INSERT INTO buyer_intent_followups(assessment_id,action_index,due_at) VALUES(?,?,?)',(id,index,action.due_at))
            c.execute("UPDATE buyer_intent_jobs SET status='Completed',stage='Awaiting human review',ai_status=?,finished_at=? WHERE id=?",(result.ai_status,now(),job_id))
            emit(c,BuyerEventType.INTENT_UPDATED,source,'intent-assessed:'+str(id),{'assessment_id':id,'source_version':source.source_version},job['actor_id'])
            audit(c,job['actor_id'],'Intent assessment persisted',id,{'job_id':job_id,'priority':priority,'review_required':True})
    except Exception as exc:
        with connection() as c:
            c.execute("UPDATE buyer_intent_jobs SET status='Failed',stage='Failed',error=?,finished_at=? WHERE id=?",(str(exc)[:1000] or type(exc).__name__,now(),job_id));audit(c,job['actor_id'],'Intent analysis failed',job_id,{'reason':str(exc)[:1000]})

def recover():
    with connection() as c:
        for row in c.execute("SELECT id FROM buyer_intent_jobs WHERE status='Running'").fetchall():
            c.execute("UPDATE buyer_intent_jobs SET status='Failed',stage='Interrupted',error='Restarted; explicit retry required',finished_at=? WHERE id=?",(now(),row['id']));audit(c,None,'Intent restart recovery',row['id'])

async def worker():
    while True:
        try:
            with connection() as c:
                config=settings(c)
                sources=[]
                if config.event_processing:
                    # Rotate bounded pages across all source kinds, retaining the cursor on restart.
                    cursor=c.execute('SELECT kind,position FROM buyer_intent_scan_cursor WHERE id=1').fetchone()
                    kind,sql=LOOKUPS[cursor['kind']]
                    rows=c.execute(sql+' LIMIT 100 OFFSET ?',(cursor['position'],)).fetchall()
                    for row in rows:
                        try:sources.append(load(c,kind,str(row['id']),{'id':None,'role':'admin'}))
                        except HTTPException:continue
                    c.execute('UPDATE buyer_intent_scan_cursor SET kind=?,position=? WHERE id=1',(cursor['kind'] if len(rows)==100 else (cursor['kind']+1)%len(LOOKUPS),cursor['position']+100 if len(rows)==100 else 0))
                job=c.execute("SELECT id FROM buyer_intent_jobs WHERE status='Queued' ORDER BY id LIMIT 1").fetchone()
            # Bounded reconciliation only when Admin explicitly enables local event processing.
            queued=0
            for source in sources:
                if queued>=config.analysis_limit:break
                with connection() as c:
                    policy=hashlib.sha256(config.model_dump_json().encode()).hexdigest()
                    if c.execute('SELECT 1 FROM buyer_intent_jobs WHERE source_type=? AND source_id=? AND source_version=? AND policy_version=?',(source.source_type,source.source_id,source.source_version,policy)).fetchone():continue
                try:enqueue(source.source_type,source.source_id,{'id':None,'role':'admin'},False)
                except HTTPException:break
                queued+=1
            if job:await asyncio.to_thread(run,job['id'])
        except asyncio.CancelledError:raise
        except Exception:
            # No provider retry loop. Failed jobs remain durable and require explicit retry.
            logging.getLogger(__name__).exception('Buyer Intent local worker iteration failed')
        await asyncio.sleep(5)
