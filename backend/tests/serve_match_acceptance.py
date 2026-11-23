"""Isolated synthetic Buyer Matching QA, never the normal database."""
import os,sys,asyncio,contextlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[2];folder=root/'frontend'/'.qa-match-stage5';folder.mkdir(exist_ok=True)
os.environ['TRADE_DATA_DIR']=str(folder);os.environ['BUYER_MATCH_AI_AUTHORIZED']='0';os.environ['DISCOVERY_SEARCH_PROVIDER']='seeds'
sys.path[:0]=[str(root/'backend'),str(root/'backend/tests')]
from test_buyer_matching import setup,seed_offer
from agents.supplier_discovery.storage import connection,now
from agents.buyer_matching import storage,service,api
from agents.buyer_rfq.storage import intake_enquiry,extract_and_persist
setup(folder)
with connection() as c:first=c.execute('SELECT count(*) FROM catalog_products').fetchone()[0]==0
if first:
    for i in (1,2,3,4,5):seed_offer(i,600)
with connection() as c:
    for id in ((3,) if first else ()):
        row=c.execute('SELECT data FROM catalog_products WHERE id=?',(id,)).fetchone();d=json.loads(row[0]);d['board']='kraft'
        c.execute('UPDATE catalog_products SET data=? WHERE id=?',(storage.dump(d),id));c.execute('UPDATE stock_watch SET base_version=? WHERE id=?',(storage.dump(d),id))
    if first:
        c.execute("UPDATE vendors SET status='prospect' WHERE id=4");c.execute("UPDATE catalog_products SET source=json_set(source,'$.demo',json('true')) WHERE id=5")
    existing=c.execute("SELECT id FROM buyer_rfqs WHERE source_id='QA-MATCH-RFQ'").fetchone()
if not existing:
    r=intake_enquiry(connection,{'id':'QA-MATCH-RFQ','company':'QA Sourcing Buyer','email':'buyer@example.invalid','message':'Formal RFQ for corrugated cartons','attachments':[]})
    extract_and_persist(connection,r['id'],'qa-match.csv',b'Product,Material,GSM,Dimensions,Quantity,Unit\nCorrugated cartons,corrugated,300,10 x 20 cm,1000,pcs\n')
    with connection() as c:
        ex=c.execute('SELECT * FROM buyer_rfq_extractions WHERE rfq_id=?',(r['id'],)).fetchone();d=json.loads(ex['draft_json']);d.update(delivery_location='Lahore',required_delivery_date='2099-01-01',missing_fields=[])
        c.execute('INSERT INTO buyer_rfq_revisions(extraction_id,version,draft_json,note,actor_id,created_at) VALUES(?,1,?,?,1,?)',(ex['id'],json.dumps(d),'QA authorized requirement correction',now()))
        c.execute("UPDATE buyer_rfq_extractions SET status='Approved' WHERE id=?",(ex['id'],));c.execute("INSERT INTO buyer_rfq_workflow(rfq_id,state,buyer_id) VALUES(?,'Ready for Matching',1)",(r['id'],))
service.recover()
from fastapi import FastAPI,Depends
from contextlib import asynccontextmanager
@asynccontextmanager
async def lifespan(app):
    task=asyncio.create_task(service.worker());yield;task.cancel()
    with contextlib.suppress(asyncio.CancelledError):await task
app=FastAPI(lifespan=lifespan);app.include_router(api.router)
@app.post('/qa/inventory-change',dependencies=[Depends(api.admin)])
def change():
    with connection() as c:c.execute("UPDATE stock_watch SET details=json_set(details,'$.quantity','200') WHERE id=1")
    service.synchronize();return {'changed':True,'scope':'Isolated upstream edit fixture only'}
@app.post('/qa/restore',dependencies=[Depends(api.admin)])
def restore():
    with connection() as c:
        for id in (1,2):c.execute("UPDATE stock_watch SET details=json_set(details,'$.quantity','600') WHERE id=?",(id,))
    service.synchronize();return {'scope':'Isolated fixture restoration only'}
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8030)
