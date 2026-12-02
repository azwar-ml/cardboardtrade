"""Buyer-only settings and audit reads. Shared provider credentials stay server-side."""
import json
import os
import datetime as dt
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from .storage import connection, now, decoded
from .workflow import live_enabled

class Settings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    international:bool=True
    lead_limit:int=Field(10,ge=1,le=10)
    country:str=Field('United States',max_length=100)
    city:str=Field('',max_length=100)
    industry:str=Field('bulk packaging buyers',max_length=150)
    product:str=Field('corrugated cartons',max_length=150)
    keywords:str=Field('',max_length=200)
    buyer_type:str=Field('',max_length=100)
    excluded_industries:list[str]=Field(default_factory=list,max_length=20)
    preferred_sources:list[Literal['company websites','business directories']]=Field(default_factory=lambda:['company websites'],min_length=1,max_length=2)
    search_budget:int=Field(3,ge=1,le=20)
    timeout_seconds:int=Field(180,ge=30,le=600)
    execution_mode:Literal['manual','scheduled']='manual'
    ai_enrichment:bool=False
    provider:Literal['duckduckgo','searxng']='duckduckgo'
    source_policy:Literal['allowlist','public']='allowlist'
    allowed_domains:list[str]=Field(default_factory=list,max_length=20)
    max_queries:int=Field(1,ge=1,le=3)
    max_pages:int=Field(3,ge=1,le=10)
    interval_seconds:int=Field(172800,ge=3600,le=2592000)

    @field_validator('allowed_domains')
    @classmethod
    def domains(cls,values):
        import re
        values=list(dict.fromkeys(v.strip().lower().removeprefix('www.') for v in values))
        if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}',v) for v in values):raise ValueError('Enter domain names only, without schemes, paths or wildcards')
        return values

    @model_validator(mode='after')
    def budget(self):
        if self.max_queries>self.search_budget:raise ValueError('Query limit exceeds buyer job allowance budget')
        return self

def attach(router, admin):
    @router.get('/settings')
    def settings():
        with connection() as c:
            row=c.execute('SELECT * FROM buyer_discovery_schedule WHERE id=1').fetchone()
        return {'settings':{**Settings().model_dump(),**json.loads(row['filters'])},'enabled':bool(row['enabled']),'live_enabled':live_enabled(),'schedule_authorized':os.getenv('BUYER_DISCOVERY_SCHEDULE_AUTHORIZED','0')=='1'}

    @router.post('/settings')
    def save(payload:Settings,user=Depends(admin)):
        with connection() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT * FROM buyer_discovery_schedule WHERE id=1').fetchone()
            from agents.operations.api import enforce_configuration
            enforce_configuration(c, 'buyer-discovery', user['id'], current, payload.model_dump(mode='json'))
            c.execute('UPDATE buyer_discovery_schedule SET filters=?,interval_seconds=?,updated_at=?,updated_by=? WHERE id=1',(payload.model_dump_json(),payload.interval_seconds,now(),user['email']))
            if current['enabled'] and current['interval_seconds']!=payload.interval_seconds:
                next_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=payload.interval_seconds)).isoformat().replace('+00:00','Z')
                c.execute('UPDATE buyer_discovery_schedule SET next_run_at=? WHERE id=1',(next_at,))
            c.execute('INSERT INTO buyer_discovery_activity(actor,action,detail,at) VALUES(?,?,?,?)',(user['email'],'Settings saved',payload.model_dump_json(),now()))
        return settings()

    @router.post('/automation/{action}')
    def automation(action:str,user=Depends(admin)):
        if action not in ('pause','resume'): raise HTTPException(422,'Choose pause or resume')
        enabled=action=='resume'
        if enabled:
            if os.getenv('BUYER_DISCOVERY_SCHEDULE_AUTHORIZED','0')!='1': raise HTTPException(403,'Recurring research requires separate authorization')
            if settings()['settings'].get('execution_mode','manual')!='scheduled':raise HTTPException(403,'Save a scheduled research scope before resuming')
            from .scheduler import readiness
            reason=readiness(settings()['settings'])
            if reason: raise HTTPException(403,reason)
        with connection() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM buyer_discovery_schedule WHERE id=1').fetchone()
            if enabled:
                from agents.operations.api import enforce_configuration
                enforce_configuration(c, 'buyer-discovery', user['id'], row, {'action':action})
            next_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=row['interval_seconds'])).isoformat().replace('+00:00','Z') if enabled else None
            c.execute('UPDATE buyer_discovery_schedule SET enabled=?,next_run_at=?,updated_at=?,updated_by=? WHERE id=1',(int(enabled),next_at,now(),user['email']))
            c.execute('INSERT INTO buyer_discovery_activity(actor,action,detail,at) VALUES(?,?,?,?)',(user['email'],'Schedule '+action,'Recurring research '+('enabled' if enabled else 'disabled'),now()))
        return {'enabled':enabled}

    @router.get('/activity')
    def activity():
        with connection() as c: return {'items':[dict(r) for r in c.execute('SELECT * FROM buyer_discovery_activity ORDER BY id DESC LIMIT 100')]}

    @router.get('/buyers')
    def buyers():
        with connection() as c: return {'items':[dict(r) for r in c.execute('SELECT id,name FROM buyers ORDER BY name')]}
