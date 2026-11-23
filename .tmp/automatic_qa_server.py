import os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'))
os.environ['TRADE_DATA_DIR']=str(root/'frontend/.qa-automatic-discovery')
os.environ['DISCOVERY_SEARCH_PROVIDER']='brave'
os.environ['DISCOVERY_SOURCE_POLICY']='public'
os.environ['BRAVE_SEARCH_API_KEY']='isolated-qa-mock-token-not-a-real-key'
os.environ['DISCOVERY_SCHEDULE_SECONDS']='0'
import httpx
from agents.supplier_discovery import providers
real_client=httpx.AsyncClient

def mock_provider(request):
 assert request.url.host == 'api.search.brave.com'
 assert request.headers['X-Subscription-Token']=='isolated-qa-mock-token-not-a-real-key'
 return httpx.Response(200,json={'web':{'results':[
  {'url':'https://www.cbi.com.pk/','title':'Corruboard Industries','description':'Mock search response pointing to an actual public manufacturer website'},
  {'url':'http://127.0.0.1/private','title':'Unsafe test result','description':'Must never be crawled'}
 ]}})
providers.httpx.AsyncClient=lambda **kwargs: real_client(transport=httpx.MockTransport(mock_provider),**kwargs)
from main import app
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8000)
