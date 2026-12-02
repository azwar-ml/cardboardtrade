import json
from collections import Counter
from datetime import datetime


def reason_for(attempt):
    detail = attempt['detail'].lower()
    if not attempt['url'] and attempt['status'] == 'Skipped':
        return 'No permitted candidates'
    if 'allowlist' in detail:
        return 'Domain not permitted by allowlist'
    if 'robots' in detail:
        return 'Blocked by robots.txt'
    if 'not permitted' in detail:
        return 'Source policy'
    if any(word in detail for word in ('listing', 'irrelevant', 'relevance', 'marketplace')):
        return 'Irrelevant or listing'
    if 'duplicate company domain' in detail:
        return 'Duplicate search domain'
    if 'recent' in detail:
        return 'Recently researched'
    if 'evidence' in detail and attempt['status'] == 'Skipped':
        return 'Insufficient evidence'
    return attempt['status']


def public_sources(activity):
    urls = []
    for row in activity:
        if row['action'] != 'Public supplier evidence recorded':
            continue
        try:
            url = json.loads(row['detail']).get('url')
        except (TypeError, ValueError, AttributeError):
            continue
        if url:
            urls.append(url)
    return urls


def describe_job(job):
    results = job['search_results']
    attempts = job['attempts']
    started, finished = job['created_at'], job['finished_at']
    accounting = [json.loads(row['detail']) for row in job['activity'] if row['action'] == 'Search accounting']
    if accounting:
        request_count = sum(entry['requests'] for entry in accounting)
    elif job['filters'].get('mode') in ('manual', 'seeds') or job['trigger_type'] == 'Public sources' or any(
        row['action'] == 'Reusing saved DuckDuckGo organic results; no new search request' for row in job['activity']
    ):
        request_count = 0
    else:
        request_count = None
    return {
        'search_requests_reserved': request_count,
        'provider': 'DuckDuckGo via SerpApi' if results or accounting or job['filters'].get('mode') == 'automatic' else 'Public websites' if job['trigger_type'] == 'Public sources' or job['filters'].get('mode') in ('manual', 'seeds') else None,
        'queries': list(dict.fromkeys(row['query'] for row in results if row['query'])),
        'results_discovered': len(results),
        'urls_crawled': len({row['url'] for row in results if row['disposition'] == 'Crawled'}),
        'candidate_outcomes': sum(bool(row['url']) for row in attempts),
        'non_candidate_attempts': sum(not row['url'] for row in attempts),
        'reasons': dict(Counter(reason_for(row) for row in attempts if row['status'] == 'Skipped')),
        'failures': sum(row['status'] == 'Failed' for row in attempts),
        'public_sources': public_sources(job['activity']),
        'duration_seconds': (datetime.fromisoformat(finished.replace('Z', '+00:00')) - datetime.fromisoformat(started.replace('Z', '+00:00'))).total_seconds() if finished else None,
    }
