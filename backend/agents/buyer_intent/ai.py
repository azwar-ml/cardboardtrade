"""Intent-specific structured adapter using the existing Gemini client and quota lock."""
import json,os
from pydantic import Field
from agents.supplier_qualification import gemini as provider
from buyer_foundation.contracts import IntentCategory,NormalizedRequirement,Evidence
from .models import Strict
from .prompts import prompt
from .rules import classify
from .storage import connection

class Interpretation(Strict):
    intent_categories:list[IntentCategory]
    extracted_requirements:list[NormalizedRequirement]=Field(default_factory=list,max_length=30)
    inferred_interests:list[NormalizedRequirement]=Field(default_factory=list,max_length=10)
    evidence_references:list[Evidence]=Field(default_factory=list,max_length=20)
    ambiguities:list[str]=Field(default_factory=list,max_length=10)

def configured():return bool(provider.credential('supplier'))
def authorized():return os.getenv('BUYER_INTENT_AI_AUTHORIZED','0')=='1'

def enrich(job_id,source,assessment,requested):
    if not requested or not authorized():assessment.ai_status='Disabled — deterministic analysis';return assessment
    if not configured():assessment.ai_status='Unavailable — Gemini credential missing';return assessment
    sent=False;model=None
    with provider.PROVIDER_LOCK:
        try:
            with connection() as c:
                c.execute('BEGIN IMMEDIATE')
                if provider.quota_reason(c):raise ValueError('Shared Gemini quota paused')
                row=c.execute('SELECT ai_status FROM buyer_intent_jobs WHERE id=?',(job_id,)).fetchone()
                if row['ai_status']=='Reserved':raise ValueError('Job already reserved an AI request')
                c.execute("UPDATE buyer_intent_jobs SET ai_status='Reserved' WHERE id=?",(job_id,))
            if len(source.text.encode())>12000:raise ValueError('Source exceeds bounded AI input; deterministic fallback')
            with provider.client('supplier') as client:
                model=provider.resolve_model(client,'supplier');sent=True
                reply=client.models.generate_content(model=model,contents=prompt('rfq' if source.source_type=='rfq' else 'enquiry')+'\nSource identity: '+source.source_type+':'+source.source_id+'@'+source.source_version+'\n'+source.text,config=provider.generation_config(model,1000,Interpretation.model_json_schema()))
            result=Interpretation.model_validate_json(reply.text)
            expected=source.source_type+':'+source.source_id+'@'+source.source_version
            for requirement in result.extracted_requirements+result.inferred_interests:
                if not requirement.evidence:raise ValueError('AI requirement lacks evidence')
                for e in requirement.evidence:
                    if e.source!=expected or not e.quote or e.quote not in source.text:raise ValueError('AI evidence does not match immutable source')
                if requirement in result.extracted_requirements and str(requirement.value).casefold() not in ' '.join(e.quote or '' for e in requirement.evidence).casefold():raise ValueError('AI factual value absent from quotation')
            for category in result.intent_categories:
                if not any(category.value in classify(e.quote or '',source.source_type) for e in result.evidence_references):raise ValueError('AI category lacks rule-validated source evidence')
            for e in result.evidence_references:
                if e.source!=expected or not e.quote or e.quote not in source.text:raise ValueError('Unsupported AI classification evidence')
            assessment.inferred_interests=result.inferred_interests
            assessment.extracted_requirements+=result.extracted_requirements
            assessment.explicitly_stated_facts+=result.extracted_requirements
            assessment.intent_categories=list(dict.fromkeys(assessment.intent_categories+result.intent_categories))
            assessment.ambiguities+=result.ambiguities
            assessment.model_version=model;assessment.ai_status='Available — evidence validated'
        except Exception as exc:
            reason=provider.safe_error(exc)
            if sent:reason,_=provider.provider_failure(exc,'supplier','buyer-intent:'+provider.identity_for('supplier',model or 'unknown'))
            assessment.ai_status='Unavailable — deterministic fallback: '+reason
    return assessment
