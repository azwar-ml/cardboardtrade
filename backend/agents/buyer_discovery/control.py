"""Read-only execution preflight. Never changes credentials or authorization."""
from .workflow import live_enabled
from agents.supplier_discovery.providers import configuration,usage_status

def blockers(scope,include_gate=True):
    config=configuration();usage=usage_status();reasons=[]
    if include_gate and not live_enabled():reasons.append('Live buyer execution is disabled. Separate Admin authorization is required.')
    if not config['search_configured']:reasons.append('DuckDuckGo via SerpApi credentials are unavailable.')
    if scope.get('source_policy','allowlist')=='allowlist' and not scope.get('allowed_domains'):reasons.append('Configure at least one permitted domain for the buyer allowlist.')
    if not scope.get('country') or not scope.get('industry'):reasons.append('Country and target industry are required.')
    queries=scope.get('max_queries',1)
    if queries>scope.get('search_budget',3):reasons.append('Query limit exceeds buyer job budget.')
    if usage.get('paused_reason'):reasons.append(usage['paused_reason'])
    if usage['used']+queries>usage['limit']:reasons.append('Insufficient shared local allowance for this query limit.')
    return reasons

def preview(scope):
    from .providers import queries_for
    from .ai import enabled as ai_enabled
    return {'scope':scope,'queries':queries_for(scope),'provider':'DuckDuckGo via SerpApi','maximum_search_allowance':scope.get('max_queries',1),'maximum_pages':scope.get('max_pages',3),'live_enabled':live_enabled(),'blockers':blockers(scope),'ai_status':'Separately authorized' if scope.get('ai_enrichment') and ai_enabled() else 'Disabled; deterministic extraction remains available'}
