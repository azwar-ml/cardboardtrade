"""Bounded Buyer Discovery orchestration; live provider use is explicitly gated."""
import os
from langgraph.graph import StateGraph, START, END
from .providers import research_buyer

def live_enabled(): return os.getenv('BUYER_DISCOVERY_LIVE_ENABLED','0') == '1'

async def execute(filters, seed_urls=None):
    if not live_enabled() and not seed_urls:
        raise RuntimeError('Buyer live research is disabled; provide authorized seed URLs or explicit enablement.')
    async def research_node(state):
        result = await research_buyer(state['filters'], state.get('seed_urls'), search_enabled=live_enabled() and not state.get('seed_urls'))
        return {'evidence': result[0], 'errors': result[1], 'metrics':result[2] if len(result)>2 else {}}
    graph=StateGraph(dict); graph.add_node('research', research_node); graph.add_edge(START,'research'); graph.add_edge('research',END)
    return await graph.compile().ainvoke({'filters': filters, 'seed_urls': seed_urls or []})
