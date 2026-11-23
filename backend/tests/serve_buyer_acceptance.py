"""Isolated browser acceptance server; no external services or business data."""
import os
import sys
from pathlib import Path
import sqlite3
root=Path(__file__).resolve().parents[2]
directory=root/'frontend'/'.qa-buyer-acceptance'
directory.mkdir(exist_ok=True)
os.environ['TRADE_DATA_DIR']=str(directory)
os.environ['BUYER_DISCOVERY_LIVE_ENABLED']='0'
sys.path.insert(0,str(root/'backend'))
schema=(root/'frontend/lib/trade/db.ts').read_text(encoding='utf-8').split('const SCHEMA = `')[1].split('`;')[0]
with sqlite3.connect(directory/'trade.db') as c:
    c.executescript(schema)
    c.execute("INSERT OR IGNORE INTO settings VALUES('seeded','2')")
    c.execute("INSERT OR IGNORE INTO users(id,name,email,initials,role,password_hash) VALUES(1,'QA Admin','qa@example.invalid','QA','admin','disabled')")
    c.execute("INSERT OR IGNORE INTO sessions VALUES('qa-buyer-browser',1,'2099-01-01')")
    c.execute("INSERT OR IGNORE INTO buyers(id,name,country) VALUES(1,'QA Existing Buyer','Pakistan')")
from agents.buyer_discovery import storage
storage.migrate()
with storage.connection() as c:
    if not c.execute('SELECT 1 FROM buyer_discovery_leads').fetchone():
        storage.save_lead(c,{'company':'QA Food Prospect','website':'https://qa.invalid','industry':'food'},'qa:fixture','QA fixture',[])
from fastapi import FastAPI
from agents.buyer_discovery.api import router
app=FastAPI();app.include_router(router)
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8026)
