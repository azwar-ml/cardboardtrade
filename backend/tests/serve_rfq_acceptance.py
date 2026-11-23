"""Local synthetic RFQ QA only; no research workers or provider integrations."""
import os,sys,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parents[2]
directory=root/'frontend'/'.qa-rfq-completion'
directory.mkdir(exist_ok=True)
os.environ['TRADE_DATA_DIR']=str(directory)
sys.path.insert(0,str(root/'backend'))
schema=(root/'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
with sqlite3.connect(directory/'trade.db') as c:
    c.executescript(schema)
    c.execute("INSERT OR IGNORE INTO settings VALUES('seeded','2')")
    c.execute("INSERT OR IGNORE INTO users(id,name,email,initials,role,password_hash) VALUES(1,'RFQ QA Admin','rfq@example.invalid','QA','admin','disabled')")
    c.execute("INSERT OR IGNORE INTO sessions VALUES('rfq-qa-session',1,'2099-01-01')")
    c.execute("INSERT OR IGNORE INTO buyers(id,name,country) VALUES(1,'QA Existing Buyer','Pakistan')")
from agents.buyer_rfq.storage import migrate
from agents.supplier_discovery.storage import connection
migrate(connection)
from fastapi import FastAPI
from agents.buyer_rfq.api import router
app=FastAPI();app.include_router(router)
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8027)
