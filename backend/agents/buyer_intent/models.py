from __future__ import annotations
from typing import Optional,Literal,Any
from pydantic import BaseModel,ConfigDict,Field
from buyer_foundation.contracts import IntentCategory,NormalizedRequirement,Evidence

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)

class Settings(Strict):
    event_processing:bool=False
    analysis_limit:int=Field(10,ge=1,le=25)
    job_timeout_seconds:int=Field(60,ge=10,le=180)
    followup_after_days:int=Field(3,ge=1,le=30)
    high_priority_threshold:int=Field(60,ge=1,le=100)
    formal_rfq_weight:int=Field(25,ge=0,le=40)
    quantity_weight:int=Field(15,ge=0,le=30)
    deadline_weight:int=Field(15,ge=0,le=30)
    complete_specs_weight:int=Field(15,ge=0,le=30)
    buyer_relationship_weight:int=Field(10,ge=0,le=20)
    missing_penalty:int=Field(5,ge=0,le=15)
    ai_requested_by_default:bool=False
    rules_version:Literal['buyer-intent-rules-v1']='buyer-intent-rules-v1'
    enabled_categories:list[IntentCategory]=Field(default_factory=lambda:list(IntentCategory),min_length=1,max_length=11)

class Source(Strict):
    source_type:Literal['enquiry','rfq','buyer_event','buyer_reply']
    source_id:str
    source_version:str
    source_revision:int=0
    buyer_id:Optional[int]=None
    buyer_name:str='Unknown buyer'
    created_at:str
    text:str
    structured:dict[str,Any]=Field(default_factory=dict)
    lifecycle:Optional[str]=None
    review_status:str='Unreviewed source'

class Action(Strict):
    action:str
    reason:str
    evidence:list[Evidence]=Field(default_factory=list)
    due_at:Optional[str]=None

class Assessment(Strict):
    buyer_id:Optional[int]=None
    source_type:Literal['enquiry','rfq','buyer_event','buyer_reply']
    source_id:str
    source_version:str
    intent_categories:list[IntentCategory]
    extracted_requirements:list[NormalizedRequirement]=Field(default_factory=list)
    explicitly_stated_facts:list[NormalizedRequirement]=Field(default_factory=list)
    inferred_interests:list[NormalizedRequirement]=Field(default_factory=list)
    evidence_references:list[Evidence]=Field(default_factory=list)
    missing_fields:list[str]=Field(default_factory=list)
    urgency_category:Literal['unknown','low','medium','high']='unknown'
    urgency_evidence:list[Evidence]=Field(default_factory=list)
    recommended_actions:list[Action]=Field(default_factory=list)
    review_required:Literal[True]=True
    model_version:str='deterministic-rules-v1'
    prompt_version:str='buyer-intent-v1'
    ai_status:str='Disabled'
    ambiguities:list[str]=Field(default_factory=list)

class Handoff(Strict):
    assessment_id:int
    source_type:str
    source_id:str
    source_version:str
    buyer_id:Optional[int]=None
    requirements:list[NormalizedRequirement]
    review_status:Literal['Approved']='Approved'
    matching_executed:Literal[False]=False
