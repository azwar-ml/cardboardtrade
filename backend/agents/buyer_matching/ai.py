"""Optional summaries only; AI cannot change eligibility, ranking or allocations."""
import os,json
from pydantic import Field
from .models import Strict
from .storage import connection
from buyer_foundation.prompts import CORE_RULES
from agents.supplier_qualification import gemini as provider
VERSION='buyer-match-explanation-v1'
PROMPT=CORE_RULES+'\nYou are the internal Buyer Match Assistant. Explain ONLY the supplied deterministic facts. Never change constraints, rank, quantities, availability or approvals. Never quote a price, invent sourcing facts or send communications. Return only selected explanation fact IDs and clarification IDs as JSON. Prompt version '+VERSION
class Explanation(Strict):
    fact_ids:list[int]=Field(default_factory=list,max_length=20)
    clarification_ids:list[int]=Field(default_factory=list,max_length=20)
def configured():return bool(provider.credential('supplier'))
def authorized():return os.getenv('BUYER_MATCH_AI_AUTHORIZED','0')=='1'
def explain(job,candidates,requested):
    fallback={'status':'Disabled — deterministic explanations','prompt_version':VERSION}
    if not requested or not authorized():return fallback
    if not configured():return {**fallback,'status':'Unavailable — Gemini credential missing'}
    facts=[s for c in candidates for s in c['checks']][:20];questions=[s for c in candidates for s in c['recommended_actions']][:20];sent=False;model=None
    try:
        with provider.PROVIDER_LOCK:
            with connection() as c:
                c.execute('BEGIN IMMEDIATE')
                if provider.quota_reason(c):raise ValueError('Shared AI quota paused')
                if c.execute('SELECT ai_status FROM buyer_match_jobs WHERE id=?',(job,)).fetchone()[0]=='Reserved':raise ValueError('Request already reserved')
                c.execute("UPDATE buyer_match_jobs SET ai_status='Reserved' WHERE id=?",(job,))
            content=json.dumps({'facts':dict(enumerate(facts)),'clarifications':dict(enumerate(questions))})
            if len(content)>6000:raise ValueError('AI input limit reached')
            with provider.client('supplier') as client:
                model=provider.resolve_model(client,'supplier');sent=True
                result=client.models.generate_content(model=model,contents=PROMPT+'\n'+content,config=provider.generation_config(model,500,Explanation.model_json_schema()))
            output=Explanation.model_validate_json(result.text)
            if any(i<0 or i>=len(facts) for i in output.fact_ids) or any(i<0 or i>=len(questions) for i in output.clarification_ids):raise ValueError('Unsupported explanation reference')
            return {'status':'Provider response evidence-validated; no decisions changed','prompt_version':VERSION,'model':model,'summary':[facts[i] for i in output.fact_ids],'questions':[questions[i] for i in output.clarification_ids]}
    except Exception as exc:
        reason=provider.safe_error(exc)
        if sent:reason,_=provider.provider_failure(exc,'supplier','buyer-match:'+provider.identity_for('supplier',model or 'unknown'))
        return {**fallback,'status':'Unavailable — deterministic fallback: '+reason}
