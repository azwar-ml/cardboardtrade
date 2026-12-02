"""Read-only execution preflight. Never changes credentials or authorization."""
from .workflow import live_enabled
from .providers import provider_label, searxng_endpoint
from .geography import buyer_market
from agents.supplier_discovery.providers import configuration,usage_status

def blockers(scope,include_gate=True):
    config=configuration();usage=usage_status();reasons=[]
    if include_gate and not live_enabled():reasons.append('Live buyer execution is disabled. Separate Admin authorization is required.')
    seeds=scope.get('mode')=='seeds'
    if seeds and not scope.get('seed_urls'):reasons.append('Authorized public seed URLs are required.')
    searxng=scope.get('provider')=='searxng'
    if searxng and not seeds and not searxng_endpoint():reasons.append('Configure the approved private SearXNG instance URL.')
    if not seeds and not searxng and not config['search_configured']:reasons.append('DuckDuckGo via SerpApi credentials are unavailable.')
    if scope.get('source_policy','allowlist')=='allowlist' and not scope.get('allowed_domains'):reasons.append('Configure at least one permitted domain for the buyer allowlist.')
    if not scope.get('country') or not scope.get('industry'):reasons.append('Country and target industry are required.')
    else:
        allowed, reason, _ = buyer_market(scope['country'])
        if not allowed: reasons.append(reason)
    queries=scope.get('max_queries',1)
    if queries>scope.get('search_budget',3):reasons.append('Query limit exceeds buyer job budget.')
    if not seeds and not searxng and usage.get('paused_reason'):reasons.append(usage['paused_reason'])
    if not seeds and not searxng and usage['used']+queries>usage['limit']:reasons.append('Insufficient shared local allowance for this query limit.')
    return reasons

def preview(scope):
    from .providers import queries_for
    from .ai import enabled as ai_enabled
    seeds=scope.get('mode')=='seeds'
    return {'scope':scope,'queries':scope.get('seed_urls',[]) if seeds else queries_for(scope),'provider':provider_label(scope),'maximum_search_allowance':0 if seeds else scope.get('max_queries',1),'maximum_pages':scope.get('max_pages',3),'live_enabled':live_enabled(),'blockers':blockers(scope),'ai_status':'Separately authorized' if scope.get('ai_enrichment') and ai_enabled() else 'Disabled; deterministic extraction remains available'}
