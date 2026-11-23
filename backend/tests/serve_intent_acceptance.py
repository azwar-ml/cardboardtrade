"""Synthetic isolated Intent acceptance server. Never imports production worker startup."""
import os,sys,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parents[2]
directory=root/'frontend'/'.qa-intent-stage4';directory.mkdir(exist_ok=True)
os.environ['TRADE_DATA_DIR']=str(directory);os.environ['BUYER_INTENT_AI_AUTHORIZED']='0'
sys.path.insert(0,str(root/'backend'))
from agents.supplier_discovery.storage import connection,now
schema=(root/'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
with connection() as c:
    c.executescript(schema);c.execute("INSERT OR IGNORE INTO settings VALUES('seeded','2')")
    c.execute("INSERT OR IGNORE INTO users(id,name,email,initials,role,password_hash) VALUES(1,'Intent QA Admin','intent@example.invalid','QA','admin','disabled'),(2,'QA Sales Owner','owner@example.invalid','OW','sales','disabled'),(3,'QA Other Sales','other@example.invalid','OT','sales','disabled')")
    c.execute("INSERT OR IGNORE INTO sessions VALUES('intent-qa-admin',1,'2099-01-01'),('intent-qa-owner',2,'2099-01-01'),('intent-qa-other',3,'2099-01-01')")
    c.execute("INSERT OR IGNORE INTO buyers(id,name,country,am_user_id,is_demo) VALUES(1,'QA Packaging Buyer','Pakistan',2,0)")
    if not c.execute('SELECT 1 FROM contacts WHERE buyer_id=1').fetchone():c.execute("INSERT INTO contacts(buyer_id,name,email) VALUES(1,'QA Contact','qa@example.invalid')")
    c.execute("INSERT OR IGNORE INTO enquiries(id,received_at,subject,first_name,last_name,email,company,country,message) VALUES('QA-INTENT-E1',?,'Buying request','QA','Contact','qa@example.invalid','QA Packaging Buyer','Pakistan','Please quote 1000 boxes kraft 300 gsm; delivery date 2099-01-01; delivery location Lahore. Please send samples.')",(now(),))
from buyer_foundation.storage import migrate as foundation
from agents.buyer_discovery.storage import migrate as discovery
from agents.buyer_rfq.storage import migrate as rfq,intake_enquiry,extract_and_persist
from agents.buyer_intent import storage,api
foundation(connection);discovery(connection);rfq(connection);storage.migrate()
from agents.buyer_intent.service import recover
recover()
with connection() as c:r=c.execute("SELECT id FROM buyer_rfqs WHERE source_id='QA-INTENT-RFQ'").fetchone()
if not r:
    result=intake_enquiry(connection,{'id':'QA-INTENT-RFQ','company':'QA Packaging Buyer','email':'qa@example.invalid','message':'Formal RFQ for cartons','attachments':[]})
    extract_and_persist(connection,result['id'],'qa-intent.csv',b'Product,Material,GSM,Quantity,Unit\nCarton,Kraft,300,2000,pcs\n')
    with connection() as c:c.execute("INSERT INTO buyer_rfq_workflow(rfq_id,state,buyer_id) VALUES(?,'Needs Review',1)",(result['id'],))
from fastapi import FastAPI,Depends
from agents.buyer_rfq.api import router as rfq_router
app=FastAPI();app.include_router(api.router);app.include_router(rfq_router)
@app.post('/qa/change',dependencies=[Depends(api.admin)])
def change():
    with connection() as c:
        old=c.execute("SELECT message FROM enquiries WHERE id='QA-INTENT-E1'").fetchone()[0]
        text='Please quote 1000 boxes kraft 300 gsm; delivery date 2099-01-01; delivery location Lahore. Please send samples.' if '2500' in old else 'Please quote 2500 boxes kraft 350 gsm; delivery date 2099-01-01; delivery location Karachi. Please send samples.'
        c.execute("UPDATE enquiries SET message=? WHERE id='QA-INTENT-E1'",(text,))
    return {'changed':True}
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8029)
