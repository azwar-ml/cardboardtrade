import json
from .storage import connection,now

def stage(job_id,name,detail=''):
    if job_id is None:return
    with connection() as c:
        c.execute('UPDATE buyer_discovery_jobs SET stage=? WHERE id=?',(name,job_id))
        c.execute('INSERT INTO buyer_discovery_activity(job_id,actor,action,detail,at) VALUES(?,?,?,?,?)',(job_id,'buyer-discovery',name,json.dumps(detail),now()))

def snapshot(job_id,metrics):
    if job_id is None:return
    with connection() as c:c.execute('INSERT OR REPLACE INTO buyer_discovery_job_reports(job_id,payload) VALUES(?,?)',(job_id,json.dumps(metrics)))
