"""Independent polling worker. SQLite claim serializes processes; no catch-up retries."""
import asyncio
import datetime as dt
import json
import sqlite3
import os
from .storage import connection, now
from .workflow import live_enabled
from .jobs import run_job
from agents.supplier_discovery.providers import configuration, usage_status

runtime = {'last_tick':None,'last_error':None,'active_jobs':0}

def readiness(filters):
    if not live_enabled(): return 'Buyer live execution disabled'
    from .geography import buyer_market
    allowed, reason, _ = buyer_market(filters.get('country'))
    if not allowed: return reason
    if filters.get('provider') == 'searxng':
        from .control import blockers
        return next(iter(blockers(filters)), None)
    if not configuration()['search_configured']: return 'Search provider unavailable'
    if filters.get('source_policy','allowlist') == 'allowlist' and not filters.get('allowed_domains'):
        return 'Buyer allowed domains required'
    if filters.get('source_policy','allowlist') not in ('public','allowlist'):return 'Invalid buyer source policy'
    if filters.get('max_queries',1)>filters.get('search_budget',3):return 'Buyer job budget exceeded'
    usage = usage_status()
    return usage.get('paused_reason') or ('Search budget exhausted' if usage['used']+filters.get('max_queries',1)>usage['limit'] else None)

def recover():
    with connection() as c:
        rows=c.execute("SELECT id FROM buyer_discovery_jobs WHERE status IN ('Queued','Running')").fetchall()
        for row in rows:
            c.execute("UPDATE buyer_discovery_jobs SET status='Failed',stage='Interrupted',error='Service restarted; no automatic retry',finished_at=? WHERE id=?",(now(),row['id']))
            c.execute('INSERT INTO buyer_discovery_activity(job_id,actor,action,detail,at) VALUES(?,?,?,?,?)',(row['id'],'buyer-scheduler','Restart recovery','Interrupted execution; manual retry required',now()))

def tick(clock=None, check=readiness):
    stamp=clock or now()
    runtime['last_tick']=stamp
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        schedule=c.execute('SELECT * FROM buyer_discovery_schedule WHERE id=1').fetchone()
        if not schedule or not schedule['enabled']: return None
        next_at=(dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))+dt.timedelta(seconds=schedule['interval_seconds'])).isoformat().replace('+00:00','Z')
        if not schedule['next_run_at']:
            c.execute('UPDATE buyer_discovery_schedule SET next_run_at=? WHERE id=1',(next_at,)); return None
        if schedule['next_run_at']>stamp: return None
        if c.execute("SELECT 1 FROM buyer_discovery_jobs WHERE status IN ('Queued','Running')").fetchone(): return None
        filters=json.loads(schedule['filters'])
        reason=check(filters)
        if not reason and check is readiness and os.getenv('BUYER_DISCOVERY_SCHEDULE_AUTHORIZED','0')!='1':reason='Recurring buyer authorization is disabled'
        if reason:
            if schedule['last_error']!=reason:
                c.execute('INSERT INTO buyer_discovery_activity(actor,action,detail,at) VALUES(?,?,?,?)',('buyer-scheduler','Schedule blocked',reason,stamp))
            c.execute('UPDATE buyer_discovery_schedule SET last_error=?,next_run_at=? WHERE id=1',(reason,next_at));return None
        try:
            job=c.execute('INSERT INTO buyer_discovery_jobs(trigger_type,actor,status,stage,filters,created_at) VALUES(?,?,?,?,?,?)',('Scheduled','buyer-scheduler','Queued','Queued',json.dumps(filters),stamp)).lastrowid
        except sqlite3.IntegrityError: return None
        c.execute('UPDATE buyer_discovery_schedule SET next_run_at=?,last_job_id=?,last_error=NULL WHERE id=1',(next_at,job))
        c.execute('INSERT INTO buyer_discovery_activity(job_id,actor,action,detail,at) VALUES(?,?,?,?,?)',(job,'buyer-scheduler','Scheduled job queued','One bounded execution; no automatic retries',stamp))
        return job,filters

async def worker():
    while True:
        try:
            claim=await asyncio.to_thread(tick)
            if claim:
                runtime['active_jobs']=1
                await asyncio.to_thread(run_job,*claim)
            runtime['last_error']=None
        except asyncio.CancelledError: raise
        except Exception as exc: runtime['last_error']=str(exc)[:300]
        finally: runtime['active_jobs']=0
        await asyncio.sleep(5)

def register(app):
    task=getattr(app.state,'buyer_scheduler_task',None)
    if task is None or task.done():
        task=asyncio.create_task(worker(),name='buyer-discovery-scheduler')
        app.state.buyer_scheduler_task=task
    return task
