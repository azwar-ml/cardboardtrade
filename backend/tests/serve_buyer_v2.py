"""Isolated V2 browser server. Provider and pages are controlled fixtures."""
import os,sys,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parents[2];directory=root/'frontend'/'.qa-buyer-v2';directory.mkdir(exist_ok=True)
os.environ['TRADE_DATA_DIR']=str(directory);os.environ['BUYER_DISCOVERY_LIVE_ENABLED']='0';os.environ['BUYER_DISCOVERY_AI_AUTHORIZED']='0'
sys.path.insert(0,str(root/'backend'))
schema=(root/'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
with sqlite3.connect(directory/'trade.db') as c:
    c.executescript(schema);c.execute("INSERT OR IGNORE INTO settings VALUES('seeded','2')")
    c.execute("INSERT OR IGNORE INTO users(id,name,email,initials,role,password_hash) VALUES(1,'V2 QA Admin','qa@example.invalid','QA','admin','disabled')")
    c.execute("INSERT OR IGNORE INTO sessions VALUES('buyer-v2-qa',1,'2099-01-01')")
    c.execute("INSERT OR IGNORE INTO buyers(id,name,country) VALUES(1,'QA Existing Buyer','Pakistan')")
from agents.buyer_discovery import storage,providers,api,control,jobs,scheduler
storage.migrate()
with storage.connection() as c:
    if not c.execute('SELECT 1 FROM buyer_discovery_leads').fetchone():
        for i in range(25):
            name=f'QA Food Prospect {i:02d}';url=f'https://fixture{i}.invalid/'
            storage.save_lead(c,{'company':name,'website':url,'city':'Lahore','country':'Pakistan','industry':'food','buyer_type':'Potential packaging consumer','relevance':'QA fixture evidence; no real demand','missing_information':['purchasing intent']},'qa:'+str(i),'QA fixture',[{'url':url,'text':name+' manufactures food in Lahore Pakistan.'}])
used=8
def config():return {'search_configured':True,'source_policy':'allowlist','allowed_domains':[],'setup_errors':[],'automatic_ready':True,'search_provider':'duckduckgo'}
def usage():return {'used':used,'limit':20,'reserved':0,'paused_reason':None}
async def search(filters,query_override=None,**kw):
    global used
    used+=1
    return query_override,[{'url':f'https://mockfood{i}.invalid/','title':f'QA Research Foods {i}','snippet':'Manufacturer of food in Lahore Pakistan'} for i in range(3)]
async def page(url,allowed,robots):
    return '<html><title>QA Research Foods '+url.split('//')[1].split('.')[0]+'</title><body>We manufacture food in Lahore Pakistan. Cartons and cardboard packaging. contact@qa.invalid</body></html>',url
providers.duckduckgo_search=search;providers.permitted_page=page
providers.configuration=config;providers.usage_status=usage
api.provider_configuration=config;api.provider_usage=usage
control.configuration=config;control.usage_status=usage
jobs.usage_status=usage;scheduler.configuration=config;scheduler.usage_status=usage
from fastapi import FastAPI,Depends
app=FastAPI();app.include_router(api.router)
@app.post('/__qa/gate',dependencies=[Depends(api.admin)])
def gate():os.environ['BUYER_DISCOVERY_LIVE_ENABLED']='1';return {'mock_provider_only':True}
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8028)
