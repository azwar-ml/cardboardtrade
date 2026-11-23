from __future__ import annotations
from decimal import Decimal
from typing import Optional,Literal
from pydantic import BaseModel,ConfigDict,Field,field_validator
from buyer_foundation.contracts import Evidence

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)

class Requirement(Strict):
    buyer_id:int=Field(gt=0)
    product:str=Field(min_length=1,max_length=500)
    material:Optional[str]=Field(None,max_length=200)
    grade:Optional[str]=Field(None,max_length=100)
    gsm:Optional[Decimal]=Field(None,gt=0,le=10000)
    dimensions:Optional[str]=Field(None,max_length=100)
    quantity:Decimal=Field(gt=0,le=1000000000)
    unit:str=Field(min_length=1,max_length=30)
    gsm_tolerance:Optional[Decimal]=Field(None,ge=0,le=100)
    dimension_tolerance_mm:Optional[Decimal]=Field(None,ge=0,le=100)
    delivery_location:Optional[str]=Field(None,max_length=300)
    delivery_date:Optional[str]=None
    budget:Optional[Decimal]=Field(None,gt=0)
    currency:Optional[Literal['PKR','USD','EUR','GBP','AED']]=None
    special_requirements:list[str]=Field(default_factory=list,max_length=20)
    evidence:list[Evidence]=Field(min_length=1,max_length=40)
    @field_validator('evidence')
    @classmethod
    def bounded_evidence(cls,value):
        if any(len(e.source)>1000 or len(e.quote or '')>4000 for e in value):raise ValueError('Evidence source/quotation exceeds bounded input limits')
        return value

class Settings(Strict):
    candidate_limit:int=Field(100,ge=1,le=500)
    max_running:int=Field(1,ge=1,le=1)
    job_timeout:int=Field(60,ge=10,le=120)
    fresh_days:int=Field(7,ge=1,le=30)
    max_gsm_tolerance:Decimal=Field(Decimal('20'),ge=0,le=100)
    max_dimension_tolerance_mm:Decimal=Field(Decimal('10'),ge=0,le=100)
    specification_weight:int=Field(40,ge=0,le=50)
    coverage_weight:int=Field(25,ge=0,le=30)
    price_weight:int=Field(10,ge=0,le=20)
    lead_weight:int=Field(10,ge=0,le=20)
    freshness_weight:int=Field(10,ge=0,le=20)
    location_weight:int=Field(5,ge=0,le=10)
    ranking_approved:bool=False
    rule_version:Literal['buyer-match-v1']='buyer-match-v1'

class Run(Strict):
    requirement_ids:list[int]=Field(min_length=1,max_length=10)
    use_ai:bool=False

class Reason(Strict):
    reason:str=Field(min_length=3,max_length=2000,pattern=r'\S.*\S')

class Decision(Reason):
    action:Literal['Approve','Reject','Reconfirm Stock','Needs Clarification']
    version:int=Field(ge=0)

class Selection(Reason):
    job_id:int
    candidate_ids:list[int]=Field(min_length=1,max_length=20)

class Allocation(Strict):
    candidate_id:int
    quantity:str

class Plan(Strict):
    allocations:list[Allocation]
    quantity:str
    unit:str
    coverage:str
    complete:bool
    reserved:Literal[False]=False
    explanation:str
