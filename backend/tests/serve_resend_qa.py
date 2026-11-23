"""Offline Resend acceptance server. Never used by normal startup."""
import argparse
import base64
import io
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
AI_BODY='QA-BOARD-2 has available now; the quantity equals 30 piece and price is unconfirmed.'
CSV=b'SKU,Product name,Category,Quantity,Stock unit,Unit price,Currency,Pricing unit,MOQ,Lead days\nQA-BOARD-1,Board one,Shipping Box,20,ton,60,PKR,ton,10,7\nQA-BOARD-2,Board two,Shipping Box,100,piece,2,USD,piece,50,3\n'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--data-dir',type=Path,required=True);parser.add_argument('--port',type=int,default=8028);args=parser.parse_args()
    directory=args.data_dir.resolve()
    if not directory.name.startswith('.qa-stock-resend-') or not (directory/'trade.db').is_file():raise SystemExit('Only initialized .qa-stock-resend- data is allowed')
    sys.path.insert(0,str(ROOT/'backend'))
    import dotenv
    dotenv.load_dotenv=lambda *a,**k:False
    os.environ.update(TRADE_DATA_DIR=str(directory),STOCK_EMAIL_MODE='mock',STOCK_ENVIRONMENT='development',STOCK_MAIL_FROM='stock@cardboardpackage.com',
        STOCK_REPLY_TO='stock@inbound.cardboardpackage.com',STOCK_INBOUND_AUTHORIZED='true',STOCK_LIVE_SEND_AUTHORIZATION='',
        STOCK_RESEND_DOMAIN_VERIFIED='false',RESEND_API_KEY='re_QA_MOCK_ONLY',STOCK_WEBHOOK_SECRET='whsec_'+base64.b64encode(b'resend-browser-fixture').decode(),
        DISCOVERY_SCHEDULE_SECONDS='0',DISCOVERY_ADMIN_ORIGINS='http://127.0.0.1:3028,http://localhost:3028',SERPAPI_API_KEY='')
    with sqlite3.connect(directory/'trade.db') as conn:
        fresh=not conn.execute("SELECT 1 FROM sqlite_master WHERE name='vendors'").fetchone()
    if fresh:
        import stock_qa
        stock_qa.prepare()
    from agents.supplier_discovery import providers
    from agents.supplier_qualification import gemini
    from agents.supplier_stock_monitor import storage
    providers.dotenv_values=lambda *a,**k:{};providers.credential=lambda:''
    gemini.settings=lambda:{'STOCK_GEMINI_KEY_NAME':'GEMINI_API_KEY_1','STOCK_GEMINI_FREE_TIER_CONFIRMED':'true','GEMINI_API_KEY_1':'qa-mock-gemini','GEMINI_MODEL':'gemini-3.5-flash-lite'}
    with storage.connection() as conn:
        payload=json.loads(conn.execute('SELECT payload FROM stock_settings').fetchone()[0]);payload['ai_enabled']=True
        conn.execute('UPDATE stock_settings SET payload=?',(json.dumps(payload),))
    def event(data):
        with (directory/'provider-mock-events.jsonl').open('a') as log:log.write(json.dumps(data)+'\n')
    import httpx
    from google import genai
    original_client=httpx.Client
    def handle(req):
        event({'provider':'Resend MOCK','method':req.method,'host':req.url.host,'path':req.url.path,'live':False})
        if req.url.host=='api.resend.com' and req.method=='POST' and req.url.path=='/emails':
            key=req.headers.get('Idempotency-Key','')
            if key.startswith('admin-draft-'):
                return httpx.Response(200,json={'id':'qa-resend-'+key})
            payload=json.loads(req.content);mid=re.search(r'stock-(\d+)@',payload['headers']['Message-ID'])[1]
            return httpx.Response(200,json={'id':'qa-resend-'+mid})
        if req.url.host=='api.resend.com' and '/receiving/' in req.url.path:
            if req.url.path.endswith('/attachments'):
                if 'qa-ai' in req.url.path:return httpx.Response(200,json={'data':[],'has_more':False})
                return httpx.Response(200,json={'data':[{'id':'csv','filename':'stock.csv','size':len(CSV),'content_disposition':'attachment',
                    'download_url':'https://inbound-cdn.resend.com/qa/stock.csv?fixture=mock','expires_at':'2099-01-01T00:00:00Z'}], 'has_more':False})
            with storage.connection() as conn:request=dict(conn.execute('SELECT * FROM stock_requests ORDER BY created_at DESC LIMIT 1').fetchone())
            body=AI_BODY if 'qa-ai' in req.url.path else 'Current stock list. Please review the attached supplier claims.'
            return httpx.Response(200,json={'from':'stock@fixture.invalid','to':['stock@inbound.cardboardpackage.com'],'text':body,'html':None,
                'subject':'MOCK provider stock reply','created_at':storage.now(),'headers':{'x-cardboard-thread':request['thread_token']},
                'authentication':{'spf':'pass','dkim':'pass','dmarc':'pass'}})
        if req.url.host=='inbound-cdn.resend.com':
            assert 'authorization' not in req.headers
            return httpx.Response(200,content=CSV)
        raise AssertionError('Unexpected provider request in offline QA')
    httpx.Client=lambda **kwargs:original_client(transport=httpx.MockTransport(handle),**kwargs)
    original_sync,original_async=original_client.send,httpx.AsyncClient.send
    def guard(client,req):
        if req.url.host not in ('127.0.0.1','localhost','testserver') and not isinstance(client._transport,httpx.MockTransport):
            event({'blocked_external_request':True,'host':req.url.host});raise AssertionError('Offline Resend QA forbids live HTTP')
    def sync(client,request,**kwargs):guard(client,request);return original_sync(client,request,**kwargs)
    async def asynchronous(client,request,**kwargs):guard(client,request);return await original_async(client,request,**kwargs)
    original_client.send=sync;httpx.AsyncClient.send=asynchronous
    class Models:
        def list(self):return [SimpleNamespace(name='models/gemini-3.5-flash-lite',supported_actions=['generateContent'])]
        def generate_content(self,**kwargs):
            event({'provider':'Gemini SDK MOCK','live':False})
            claims=[{'product_ref':'QA-BOARD-2','field':field,'value':value,'quote':AI_BODY,'source':0} for field,value in [('quantity','30'),('quantity_unit','piece')]]
            return SimpleNamespace(text=json.dumps({'claims':claims}),usage_metadata=SimpleNamespace(prompt_token_count=50,candidates_token_count=30,thoughts_token_count=0))
    class GenAI:
        def __init__(self,**kwargs):self.models=Models()
        def close(self):pass
    from google import genai
    genai.Client=GenAI
    from fastapi import Depends,HTTPException
    from agents.supplier_discovery.api import admin
    from main import app
    @app.post('/__qa/mode',dependencies=[Depends(admin)])
    def mode(body:dict):
        if body.get('mode') not in ('mock','resend'):raise HTTPException(400,'Invalid QA mode')
        live=body['mode']=='resend';os.environ.update(STOCK_EMAIL_MODE=body['mode'],STOCK_ENVIRONMENT='production' if live else 'development',
            STOCK_RESEND_DOMAIN_VERIFIED='true' if live else 'false',STOCK_LIVE_SEND_AUTHORIZATION='authorized' if live else '')
        return {'provider':'MOCK TRANSPORT ONLY','mode':body['mode'],'real_emails':0}
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)


if __name__=='__main__':main()
