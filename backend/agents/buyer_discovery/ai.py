"""Optional one-request enrichment; supplier SDK/config reused, buyer audit kept separate."""
import json
import os
from pydantic import BaseModel,Field,ConfigDict
from agents.supplier_qualification import gemini as provider
from buyer_foundation.prompts import prompt_for
from .storage import connection,now

def enabled():return os.getenv('BUYER_DISCOVERY_AI_AUTHORIZED','0')=='1'

class Annotation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id:str
    quote:str=Field(min_length=3,max_length=500)
    interpretation:str=Field(max_length=500)
class Enrichment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    facts:list[Annotation]=Field(default_factory=list,max_length=8)
    inferred_interests:list[Annotation]=Field(default_factory=list,max_length=8)
    ambiguities:list[str]=Field(default_factory=list,max_length=8)

def enrich(job_id,evidence):
    if not enabled():return {'status':'Disabled','reason':'Separate Gemini authorization required'}
    if not provider.credential('supplier'):return {'status':'Unavailable','reason':'Shared Gemini credential missing'}
    sources={e.id:e for e in evidence if e.kind!='search'}
    if not sources:return {'status':'Skipped','reason':'No retrieved page evidence'}
    with provider.PROVIDER_LOCK:
        sent=False;model=None
        try:
            with connection() as c:
                c.execute('BEGIN IMMEDIATE')
                if provider.quota_reason(c):return {'status':'Unavailable','reason':'Shared Gemini quota paused'}
                if c.execute('SELECT 1 FROM buyer_discovery_ai_runs WHERE job_id=?',(job_id,)).fetchone():return {'status':'Skipped','reason':'Job AI request already reserved'}
                c.execute('INSERT INTO buyer_discovery_ai_runs(job_id,status,created_at) VALUES(?,?,?)',(job_id,'Reserved',now()))
            payload=json.dumps([{'id':s.id,'url':s.url,'text':s.text[:1500]} for s in list(sources.values())[:5]])
            if len(payload.encode())>10000:raise ValueError('Buyer AI input budget exceeded')
            with provider.client('supplier') as client:
                model=provider.resolve_model(client,'supplier')
                sent=True
                response=client.models.generate_content(model=model,contents=prompt_for('buyer_relevance')+'\nNever infer purchase orders, contacts or active demand. Separate supplied facts from potential interests. Every annotation needs exact quote and source_id. Facts interpretation must be an exact substring of its quotation. Inferences must be qualified as potential and never as established demand.\n'+payload,config=provider.generation_config(model,800,Enrichment.model_json_schema()))
            parsed=Enrichment.model_validate_json(response.text)
            for item in parsed.facts+parsed.inferred_interests:
                if item.source_id not in sources or item.quote not in sources[item.source_id].text:raise ValueError('AI annotation lacks exact retrieved evidence')
            for item in parsed.facts:
                if item.interpretation.casefold() not in item.quote.casefold():raise ValueError('AI factual value must occur in its source quotation')
            result={'status':'Available','prompt_version':'buyer-foundation-v1','model':model,'analysis':parsed.model_dump()}
        except Exception as exc:
            reason=provider.safe_error(exc)
            if sent:reason,_=provider.provider_failure(exc,'supplier','buyer:'+provider.identity_for('supplier',model or 'unknown'))
            result={'status':'Unavailable','reason':reason}
        with connection() as c:c.execute('UPDATE buyer_discovery_ai_runs SET status=?,detail=? WHERE job_id=?',(result['status'],json.dumps(result),job_id))
        return result
