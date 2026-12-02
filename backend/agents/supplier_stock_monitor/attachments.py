"""Shared, bounded attachment validation for Admin uploads and provider retrieval."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from .storage import connection, required, settings, folder, audit, now
from . import mail
from agents.supplier_catalog_intake.parsers import check_file

FAILURE_PREFIX='Attachment retrieval: '


def scan_file(path, required=False):
    scanner=shutil.which('clamscan')
    if not scanner:
        if required:raise ValueError('A malware scanner is required but unavailable')
        return 'Unavailable: scanner not installed'
    try:
        result=subprocess.run([scanner,'--no-summary',str(path)],capture_output=True,timeout=20)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError('Malware scanner failed; attachment rejected') from None
    if result.returncode==1:raise ValueError('Malware detected; attachment rejected')
    if result.returncode!=0:raise ValueError('Malware scanner failed; attachment rejected')
    return 'Clean'


def prepare(name,data,limit):
    if len(data)>limit:raise ValueError('Attachment exceeds configured limit')
    name=Path(str(name).replace('\\','/')).name[:150]
    kind=check_file(name,data)
    digest=hashlib.sha256(data).hexdigest();stored=digest+'.'+kind;target=folder('attachments')/stored
    created=not target.exists()
    if created:target.write_bytes(data)
    try:
        scan=scan_file(target,required=os.getenv('STOCK_REQUIRE_MALWARE_SCAN')=='true')
    except ValueError:
        if created:target.unlink(missing_ok=True)
        raise ValueError('Attachment malware validation failed or unavailable; attachment rejected') from None
    return {'name':name,'kind':kind,'sha256':digest,'size':len(data),'stored_name':stored,'scan_status':scan,'data':data}


def ensure_editable(conn,message_id):
    message=required(conn,'stock_messages',message_id)
    job=conn.execute('SELECT status FROM stock_jobs WHERE message_id=?',(message_id,)).fetchone()
    if message['direction']!='incoming' or message['status']=='Quarantined' or (job and job[0] not in ('Received','Failed')):
        raise ValueError('Add attachments to a matched reply before queuing processing')
    return message


def store(conn,message_id,prepared,actor,provider_id=None):
    message=ensure_editable(conn,message_id)
    existing=conn.execute('SELECT 1 FROM stock_attachments WHERE message_id=? AND sha256=?',(message_id,prepared['sha256'])).fetchone()
    if existing:return False
    if conn.execute('SELECT count(*) FROM stock_attachments WHERE message_id=?',(message_id,)).fetchone()[0]>=4:
        raise ValueError('Maximum four attachments per reply')
    target=folder('attachments')/prepared['stored_name']
    if not target.exists():target.write_bytes(prepared['data'])
    conn.execute("INSERT INTO stock_attachments(message_id,name,kind,sha256,size,stored_name,status,scan_status,created_at) VALUES(?,?,?,?,?,?,'Stored',?,?)",
        (message_id,prepared['name'],prepared['kind'],prepared['sha256'],prepared['size'],prepared['stored_name'],prepared['scan_status'],now()))
    audit(conn,actor,'Attachment captured',{'sha256':prepared['sha256'],'size':prepared['size'],
          'scan':prepared['scan_status'],'provider_attachment_id':provider_id},message['request_id'],message_id)
    return True


def retrieve(message_id,actor=None):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        message=ensure_editable(conn,message_id)
        if message['simulated'] or not str(message['source_id'] or '').startswith('resend:'):
            raise ValueError('Provider retrieval requires a matched Resend message')
        limit=settings(conn).attachment_mb*1024*1024
        job=conn.execute('SELECT stage,updated_at FROM stock_jobs WHERE message_id=?',(message_id,)).fetchone()
        from .domain import timestamp
        if job and job['stage']=='Fetching provider attachments' and (timestamp(now())-timestamp(job['updated_at'])).total_seconds()<300:
            raise ValueError('Attachment retrieval is already in progress')
        conn.execute('UPDATE stock_messages SET error=? WHERE id=?',(FAILURE_PREFIX+'pending retrieval; processing is blocked',message_id))
        conn.execute("UPDATE stock_jobs SET stage='Fetching provider attachments',updated_at=? WHERE message_id=?",(now(),message_id))
    try:
        files=mail.ResendInbound().attachments(message['source_id'].split(':',1)[1],limit)
        prepared=[(prepare(file['name'],file['data'],limit),file['provider_attachment_id']) for file in files]
        with connection() as conn:
            conn.execute('BEGIN IMMEDIATE');ensure_editable(conn,message_id)
            added=sum(store(conn,message_id,item,actor,provider_id) for item,provider_id in prepared)
            conn.execute('UPDATE stock_messages SET error=NULL WHERE id=? AND error LIKE ?',(message_id,FAILURE_PREFIX+'%'))
            conn.execute("UPDATE stock_jobs SET error=NULL,stage='Attachments captured',updated_at=? WHERE message_id=? AND status IN ('Received','Failed')",(now(),message_id))
            audit(conn,actor,'Provider attachments retrieved',{'count':len(files),'added':added},message['request_id'],message_id)
        return {'status':'Stored','count':len(files),'added':added}
    except (ValueError,OSError) as exc:
        # Persist the message and failure, but do not queue a partial evidence set.
        detail=str(exc) if isinstance(exc,mail.ProviderError) else 'Source is invalid, unsafe, unsupported or over limit'
        reason=FAILURE_PREFIX+detail+'. Review provider evidence and explicitly retry.'
        with connection() as conn:
            conn.execute('UPDATE stock_messages SET error=? WHERE id=?',(reason,message_id))
            conn.execute("UPDATE stock_jobs SET error=?,stage='Attachment review required',updated_at=? WHERE message_id=? AND status IN ('Received','Failed')",(reason,now(),message_id))
            audit(conn,actor,'Provider attachment retrieval failed',{'reason':reason},message['request_id'],message_id)
        return {'status':'Failed','reason':reason}
