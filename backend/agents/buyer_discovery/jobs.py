"""Shared bounded executor for manual, background and scheduled buyer research."""
import asyncio
import json
from .storage import connection,now,save_lead
from .workflow import execute,live_enabled
from .candidates import from_evidence
from .progress import stage
from .providers import provider_label
from .control import blockers
from .ai import enrich
from .geography import buyer_market,infer_country
from agents.supplier_discovery.providers import usage_status

def run_job(job_id,payload):
    found=dups=examined=0;errors=[];decisions=[];report={};started=now()
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT status FROM buyer_discovery_jobs WHERE id=?',(job_id,)).fetchone()
        if not row or row['status']!='Queued':return
        c.execute("UPDATE buyer_discovery_jobs SET status='Running',stage='Preparing queries' WHERE id=?",(job_id,))
    before=usage_status()['used']
    try:
        reasons=blockers(payload)
        if reasons:raise ValueError('; '.join(reasons))
        scope={**payload,'_job_id':job_id}
        stage(job_id,'Preparing queries')
        result=asyncio.run(asyncio.wait_for(execute(scope,payload.get('seed_urls',[])),timeout=payload.get('timeout_seconds',180)))
        report=result.get('metrics',{});errors.extend(result.get('errors',[]))
        stage(job_id,'Validating evidence')
        enrichment=enrich(job_id,result.get('evidence',[])) if payload.get('ai_enrichment') else {'status':'Disabled','reason':'Deterministic extraction requested'}
        report['ai']=enrichment
        for source in result.get('evidence',[]):
            if source.kind=='search':continue
            if found >= payload.get('lead_limit', 10): break
            examined+=1
            try:
                data=from_evidence(source, international=payload.get('international', False))
                data['country']=data.get('country') or infer_country(source.text,source.url)
                allowed, reason, observed_code = buyer_market(data['country'])
                if not allowed:raise ValueError('Unknown geography: no single country is supported by the page; excluded, never treated as eligible' if not observed_code else reason)
                _, _, requested_code = buyer_market(payload.get('country'))
                if requested_code and requested_code != observed_code:raise ValueError('Requested country not supported by page evidence')
                if payload.get('city') and data['city'].casefold()!=payload['city'].casefold():raise ValueError('Requested city not supported by page evidence')
                if payload.get('international') and requested_code == observed_code:
                    data['country'] = payload.get('country', '')
                targets=[t for t in ('food','fmcg','beverage','pharmaceutical','textile','electronics','consumer goods') if t in payload.get('industry','').casefold()]
                if targets and not payload.get('international') and not any(t in data['industry'] for t in targets):raise ValueError('Target industry not supported by retrieved manufacturing evidence')
                text=source.text.casefold()
                if any(term.casefold() in text for term in payload.get('excluded_industries',[])):raise ValueError('Page matches excluded industry')
                if data['buyer_type'].startswith('Uncertain'):raise ValueError('No supported packaging-consuming industry evidence; manual investigation required')
                stage(job_id,'Deduplicating',{'company':data['company']})
                stage(job_id,'Saving candidates',{'company':data['company']})
                evidence=[source.model_dump(mode='json'),{'facts':{'identity':data['company'],'industry':data['industry'],'city':data['city']},'confidence':data.get('confidence'),'demand_excerpt':data.get('demand_excerpt'),'inferred_interests':[],'ai_enrichment':enrichment}]
                with connection() as c:
                    c.execute('BEGIN IMMEDIATE')
                    lead,duplicate=save_lead(c,data,'public:'+source.url,'Retrieved business page',evidence,job_id)
                    if lead:
                        c.execute('UPDATE buyer_discovery_leads SET email=?,phone=? WHERE id=?',(data['email'],data['phone'],lead))
                found+=int(bool(lead));dups+=int(duplicate)
                decisions.append({'url':source.url,'company':data['company'],'decision':('Duplicate' if duplicate else 'Pending Review') if lead else 'Previously recorded source','duplicate_warning':duplicate})
            except ValueError as exc:decisions.append({'url':source.url,'decision':'Excluded','reason':str(exc)})
        attempted=report.get('pages_attempted',0);retrieved=report.get('pages_retrieved',0)
        status='Completed with warnings' if errors or any(d['decision']=='Excluded' for d in decisions) else 'Completed'
        if errors and attempted and not retrieved:status='Failed'
        if errors and not report.get('queries') and not retrieved:status='Failed'
        if errors and report.get('queries') and all(q['status']=='Failed' for q in report['queries']) and not retrieved:status='Failed'
    except Exception as exc:
        with connection() as c:
            partial=c.execute('SELECT payload FROM buyer_discovery_job_reports WHERE job_id=?',(job_id,)).fetchone()
            if partial:report=json.loads(partial['payload'])
        errors.append(str(exc)[:1000] or type(exc).__name__);status='Partially completed' if report.get('pages_retrieved') else 'Failed'
    report.update({'started_at':started,'finished_at':now(),'candidates_examined':examined,'accepted_candidates':found,'duplicates':dups,'decisions':decisions,'errors':errors,'shared_allowance_before':before,'shared_allowance_after':usage_status()['used'],'provider':provider_label(payload)})
    with connection() as c:
        c.execute('INSERT OR REPLACE INTO buyer_discovery_job_reports(job_id,payload) VALUES(?,?)',(job_id,json.dumps(report)))
        c.execute('UPDATE buyer_discovery_jobs SET status=?,stage=?,found=?,duplicates=?,error=?,finished_at=? WHERE id=?',(status,status,found,dups,json.dumps(errors) if errors else None,now(),job_id))
    stage(job_id,status,{'found':found,'duplicates':dups,'errors':errors})
