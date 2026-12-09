"""Buyer orchestration over shared search ledger, safe retrieval and HTML extraction."""
import json
import os
import re
import datetime as dt
import uuid
from urllib.parse import urlsplit

import httpx
from crawlee import ConcurrencySettings
from crawlee.crawlers import BasicCrawler
from crawlee.storages import RequestQueue
from agents.supplier_discovery.providers import duckduckgo_search,configuration,usage_status
from agents.supplier_discovery.safety import permitted_page
from agents.supplier_discovery.extraction import extract
from agents.supplier_discovery.storage import domain,now
from agents.supplier_qualification.models import Evidence
from agents.supplier_qualification.gemini import safe_error
from agents.supplier_discovery.extraction import url_exclusion
from .geography import buyer_market
from .progress import stage,snapshot

def searxng_endpoint():
    url = os.getenv('BUYER_DISCOVERY_SEARXNG_URL', '').strip().rstrip('/')
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment):
            return url + '/search'
    except ValueError:
        pass
    return None


def provider_label(scope):
    if scope.get('mode') == 'seeds':
        return 'Authorized seed URLs'
    return 'SearXNG' if scope.get('provider') == 'searxng' else 'DuckDuckGo via SerpApi'


async def searxng_search(query):
    endpoint = searxng_endpoint()
    if endpoint is None:
        raise ValueError('Configure the approved private SearXNG instance URL')
    async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
        async with client.stream('GET', endpoint, params={'q': query, 'format': 'json', 'categories': 'general'}) as response:
            response.raise_for_status()
            body = bytearray()
            async for part in response.aiter_bytes():
                body.extend(part)
                if len(body) > 1024 * 1024:
                    raise ValueError('SearXNG response exceeds the size limit')
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get('results'), list):
        raise ValueError('SearXNG response does not contain a results list')
    results = []
    for result in payload['results'][:20]:
        if not isinstance(result, dict) or not isinstance(result.get('url'), str):
            continue
        try:
            parsed = urlsplit(result['url'])
        except ValueError:
            continue
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
            continue
        results.append({'url': result['url'], 'title': str(result.get('title') or '')[:300],
                        'snippet': str(result.get('content') or '')[:1000]})
    return results


# DuckDuckGo locale (kl) for each target country. Countries DuckDuckGo has no locale for use the worldwide one.
LOCALES = {
    'AE': 'ae-en', 'SA': 'sa-en', 'QA': 'qa-en', 'KW': 'kw-en', 'BH': 'bh-en', 'OM': 'om-en', 'US': 'us-en',
    'DE': 'de-de', 'NL': 'nl-nl', 'FR': 'fr-fr', 'IT': 'it-it', 'ES': 'es-es', 'PL': 'pl-pl',
    'AT': 'at-de', 'BE': 'be-fr', 'BG': 'bg-bg', 'CZ': 'cz-cs', 'DK': 'dk-da', 'EE': 'ee-et', 'FI': 'fi-fi', 'GR': 'gr-el',
    'HR': 'hr-hr', 'HU': 'hu-hu', 'IE': 'ie-en', 'LT': 'lt-lt', 'LV': 'lv-lv', 'PT': 'pt-pt', 'RO': 'ro-ro', 'SE': 'se-sv',
    'SI': 'sl-sl', 'SK': 'sk-sk',
}
WORLDWIDE_LOCALE = 'wt-wt'


def locale_for(country):
    """DuckDuckGo locale for the buyer's target country (never the Pakistan one used for suppliers)."""
    return LOCALES.get(buyer_market(country)[2] or '', WORLDWIDE_LOCALE)


# Who actually buys cardboard boxes. Queries start from these, never from the packaging product itself.
BUYER_SEGMENTS = ('food manufacturer', 'e-commerce brand', '3PL fulfillment center', 'FMCG distributor',
                  'beverage producer', 'retail chain', 'cosmetics brand', 'consumer electronics brand')
SELLER_EXCLUSIONS = ('packaging manufacturer', 'packaging supplier', 'carton manufacturer', 'corrugated box manufacturer')
GENERIC_INDUSTRY = re.compile(r'\bpackag|\bbulk\b|\bbuyers?\b', re.I)


def segments_for(filters):
    """Buyer types to search for, most specific first: the chosen buyer type, the chosen industry, then the defaults."""
    chosen = [str(filters.get('buyer_type') or '').strip()]
    industry = str(filters.get('industry') or '').strip()
    if industry and not GENERIC_INDUSTRY.search(industry):
        chosen.append(industry)
    return list(dict.fromkeys(v for v in chosen + list(BUYER_SEGMENTS) if v))


def build_query(segment, filters):
    """One query: buyer segment + place + the user's own keywords, with packaging sellers excluded."""
    place = [filters.get('city', ''), filters.get('country') or '']
    body = ' '.join(dict.fromkeys(' '.join([segment] + place + [str(filters.get('keywords') or '')]).split()))
    exclusions = dict.fromkeys(SELLER_EXCLUSIONS + tuple(filters.get('excluded_industries', [])))
    excludes = ' '.join('-"' + v.replace('"', '') + '"' for v in exclusions if v)
    return (body[:max(0, 599 - len(excludes))].rstrip() + ' ' + excludes).strip()[:600]


def query_for(filters):
    return build_query(segments_for(filters)[0], filters)


def queries_for(filters):
    count = min(3, max(1, int(filters.get('max_queries', 1))))
    return [build_query(segment, filters) for segment in segments_for(filters)[:count]]

async def research_buyer(filters,seed_urls=None,search_enabled=False):
    job_id=filters.get('_job_id');evidence=[];errors=[]
    metrics={'queries':[],'pages_attempted':0,'pages_retrieved':0,'sources_rejected':[],'provider':provider_label(filters),'provider_requests':0,'cache_hits':0}
    snapshot(job_id,metrics)
    urls=list(seed_urls or [])
    if search_enabled:
        for query in queries_for(filters):
            stage(job_id,'Searching',{'query':query})
            try:
                if filters.get('provider') == 'searxng':
                    metrics['provider_requests'] += 1
                    results = await searxng_search(query)
                    delta, cached = 0, False
                else:
                    before=usage_status()['used']
                    _,results=await duckduckgo_search(filters,query_override=query,region=locale_for(filters.get('country')))
                    delta=max(0,usage_status()['used']-before)
                    cached=delta==0
                metrics['queries'].append({'query':query,'status':'Completed','cached':cached})
                metrics['cache_hits']+=int(cached)
                # A successful uncached adapter call reserved one search allowance unit.
                metrics['provider_requests']+=delta
                snapshot(job_id,metrics)
                for r in results:
                    if url_exclusion(r['url']):
                        metrics['sources_rejected'].append({'url':r['url'],'reason':'Directory or listing page: '+url_exclusion(r['url'])});continue
                    if filters.get('preferred_sources',['company websites'])==['company websites'] and re.search(r'\bdirectory\b|\btop \d+\b|\blist of companies\b',r['title'],re.I):
                        metrics['sources_rejected'].append({'url':r['url'],'reason':'Directory-style result excluded by company-website preference'})
                        continue
                    evidence.append(Evidence(id='search-'+str(len(evidence)),url=r['url'],observed_at=now(),kind='search',text=(r['title']+'\n'+r['snippet'])[:16000]))
                    urls.append(r['url'])
            except Exception as exc:
                reason=safe_error(exc);errors.append(reason)
                metrics['queries'].append({'query':query,'status':'Failed','error':reason,'allowance_consumed': 'No SerpApi allowance used' if filters.get('provider')=='searxng' else 'See shared ledger delta; failure may have reserved allowance'})
                snapshot(job_id,metrics)
                break  # No retries or fallback charges after provider failure.
    stage(job_id,'Processing results',{'urls_found':len(urls)})
    config=configuration()
    allowed=None if filters.get('source_policy',config['source_policy'])=='public' else set(filters.get('allowed_domains',config['allowed_domains']))
    unique=[];hosts=set()
    for url in urls:
        exclusion=url_exclusion(url)
        if exclusion:
            metrics['sources_rejected'].append({'url':url,'reason':'Directory or listing page: '+exclusion})
            continue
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
            fields,source=(extract(html,final,international=True) if filters.get('international')
                           else extract(html,final))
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
