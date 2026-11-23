"""Buyer orchestration over shared search ledger, safe retrieval and HTML extraction."""
import asyncio
import datetime as dt
import uuid
from crawlee import ConcurrencySettings
from crawlee.crawlers import BasicCrawler
from crawlee.storages import RequestQueue
from agents.supplier_discovery.providers import duckduckgo_search,configuration,usage_status
from agents.supplier_discovery.safety import permitted_page
from agents.supplier_discovery.extraction import extract
from agents.supplier_discovery.storage import domain,now
from agents.supplier_qualification.models import Evidence
from agents.supplier_qualification.gemini import safe_error
from .progress import stage,snapshot

def query_for(filters):
    parts=[filters.get('country') or 'Pakistan',filters.get('city',''),filters.get('industry') or 'food beverage FMCG manufacturers','packaging consumers',filters.get('buyer_type',''),filters.get('product',''),filters.get('keywords','')]
    return ' '.join(dict.fromkeys(' '.join(parts).split()))[:600]

def queries_for(filters):
    count=min(3,max(1,int(filters.get('max_queries',1))))
    base=query_for(filters)
    variants=[base+' branded products manufacturing',base+' official company manufacturing facilities',base+' products distribution operations']
    defaults=['packaging supplier','carton manufacturer','packaging machinery']
    exclusions=dict.fromkeys(defaults+filters.get('excluded_industries',[]))
    excludes=' '.join('-"'+v.replace('"','')+'"' for v in exclusions if v)
    # Reserve space for the supplier exclusions even at the provider limit.
    return [(q[:max(0,599-len(excludes))].rstrip()+' '+excludes).strip()[:600] for q in variants[:count]]

async def research_buyer(filters,seed_urls=None,search_enabled=False):
    job_id=filters.get('_job_id');evidence=[];errors=[]
    metrics={'queries':[],'pages_attempted':0,'pages_retrieved':0,'sources_rejected':[],'provider':'DuckDuckGo via SerpApi','provider_requests':0,'cache_hits':0}
    snapshot(job_id,metrics)
    urls=list(seed_urls or [])
    if search_enabled:
        for query in queries_for(filters):
            stage(job_id,'Searching',{'query':query})
            try:
                before=usage_status()['used']
                _,results=await duckduckgo_search(filters,query_override=query)
                delta=max(0,usage_status()['used']-before)
                cached=delta==0
                metrics['queries'].append({'query':query,'status':'Completed','cached':cached})
                metrics['cache_hits']+=int(cached)
                # A successful uncached adapter call reserved one search allowance unit.
                metrics['provider_requests']+=delta
                snapshot(job_id,metrics)
                for index,r in enumerate(results):
                    import re
                    if filters.get('preferred_sources',['company websites'])==['company websites'] and re.search(r'\bdirectory\b|\btop \d+\b|\blist of companies\b',r['title'],re.I):
                        metrics['sources_rejected'].append({'url':r['url'],'reason':'Directory-style result excluded by company-website preference'})
                        continue
                    evidence.append(Evidence(id='search-'+str(len(evidence)),url=r['url'],observed_at=now(),kind='search',text=(r['title']+'\n'+r['snippet'])[:16000]))
                    urls.append(r['url'])
            except Exception as exc:
                reason=safe_error(exc);errors.append(reason)
                metrics['queries'].append({'query':query,'status':'Failed','error':reason,'allowance_consumed':'See shared ledger delta; failure may have reserved allowance'})
                snapshot(job_id,metrics)
                break  # No retries or fallback charges after provider failure.
    stage(job_id,'Processing results',{'urls_found':len(urls)})
    config=configuration()
    allowed=None if filters.get('source_policy',config['source_policy'])=='public' else set(filters.get('allowed_domains',config['allowed_domains']))
    unique=[];hosts=set()
    for url in urls:
        host=domain(url)
        if not host or host in hosts:continue
        hosts.add(host)
        if allowed is not None and host not in allowed:
            metrics['sources_rejected'].append({'url':url,'reason':'Outside buyer allowlist'});continue
        unique.append(url)
    maximum=min(10,max(1,int(filters.get('max_pages',3))))
    urls=unique[:maximum]
    if not urls:return evidence,errors,metrics
    queue=await RequestQueue.open(name='buyer-'+uuid.uuid4().hex)
    robots={}
    crawler=BasicCrawler(request_manager=queue,max_request_retries=0,use_session_pool=False,retry_on_blocked=False,
        request_handler_timeout=dt.timedelta(seconds=60),concurrency_settings=ConcurrencySettings(min_concurrency=1,max_concurrency=1,desired_concurrency=1))
    @crawler.router.default_handler
    async def handle(context):
        url=context.request.url;metrics['pages_attempted']+=1
        stage(job_id,'Crawling permitted websites',{'url':url,'attempted':metrics['pages_attempted']})
        snapshot(job_id,metrics)
        try:
            html,final=await permitted_page(url,allowed,robots)
            metrics['pages_retrieved']+=1
            snapshot(job_id,metrics)
            stage(job_id,'Extracting company identities',{'url':final})
            fields,source=extract(html,final)
            fields['identity_basis']='Retrieved structured metadata / page title or heading'
            fields['source_type']='company website; official identity requires Admin review'
            evidence.append(Evidence(id='page-'+str(len(evidence)),url=final,observed_at=now(),kind='independent',fields=fields,text=source['text_excerpt']))
        except Exception as exc:
            reason=safe_error(exc);errors.append(reason);metrics['sources_rejected'].append({'url':url,'reason':reason})
            snapshot(job_id,metrics)
    @crawler.failed_request_handler
    async def failed(context,error):
        reason=safe_error(error);errors.append(reason);metrics['sources_rejected'].append({'url':context.request.url,'reason':reason})
    try:await crawler.run(urls)
    finally:await queue.drop()
    return evidence,errors,metrics
