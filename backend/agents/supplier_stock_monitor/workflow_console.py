from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import Field

from agents.buyer_intent import service
from agents.supplier_discovery.api import admin
from .models import Strict
from .storage import connection

router = APIRouter(prefix='/api/v1/stock/workflow-console', dependencies=[Depends(admin)])


class Handoff(Strict):
    rfq_id: str = Field(min_length=1, max_length=200)


@router.get('')
def overview():
    with connection() as conn:
        sources = [dict(row) for row in conn.execute("""SELECT r.id,r.buyer_company
            FROM buyer_rfqs r JOIN buyer_rfq_workflow w ON w.rfq_id=r.id
            WHERE w.buyer_id IS NOT NULL AND w.state<>'Closed' AND r.status<>'Rejected' AND EXISTS (
                SELECT 1 FROM buyer_rfq_extractions x WHERE x.rfq_id=r.id AND x.status='Approved')
            AND NOT EXISTS (SELECT 1 FROM buyer_rfq_extractions x
                WHERE x.rfq_id=r.id AND x.status NOT IN ('Approved','Rejected','Failed'))
            ORDER BY r.created_at DESC LIMIT 100""")]
        jobs = [dict(row) for row in conn.execute("""SELECT j.id,j.event_id,j.source_id,j.source_version,
            j.status,j.stage,j.error,j.created_at,j.finished_at,a.id assessment_id
            FROM buyer_intent_jobs j LEFT JOIN buyer_intent_assessments a ON a.job_id=j.id
            WHERE j.source_type='rfq' ORDER BY j.id DESC LIMIT 50""")]
    return {'sources': sources, 'jobs': jobs}


@router.post('', status_code=202)
def handoff(payload: Handoff, tasks: BackgroundTasks, user=Depends(admin)):
    job = service.enqueue('rfq', payload.rfq_id, user, reviewed_rfq_only=True)
    if job['status'] == 'Queued':
        tasks.add_task(service.run, job['id'])
    return {key: job[key] for key in ('id','event_id','status','stage')}
