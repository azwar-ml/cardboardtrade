"""Report baseline lead quality against labeled synthetic pages and identity pairs.

Run from backend with providers disabled and mock email:
    CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock PYTHONPATH=. python tests/bench_lead_quality.py

This benchmark evaluates deterministic post-fetch stages. It does not launch a
server, fetch a URL, estimate purchase intent or predict live lead yield.
"""
import json
import os
import sqlite3
import sys
from contextlib import closing
from html import escape
from pathlib import Path
CORPUS = Path(__file__).parent / 'fixtures' / 'lead_quality_corpus.json'
OBSERVED_AT = '2026-12-03T00:00:00Z'


def require_offline_mode():
    if os.getenv('CARDBOARD_DISABLE_PROVIDERS') != '1' or os.getenv('STOCK_EMAIL_MODE') != 'mock':
        raise SystemExit('Set CARDBOARD_DISABLE_PROVIDERS=1 and STOCK_EMAIL_MODE=mock')


def block_network(event, _args):
    if event.startswith('socket.'):
        raise RuntimeError(f'Network access is disabled for the offline benchmark ({event})')

def fixture_html(page):
    organization = {
        '@type': 'Organization',
        'name': page['company'],
        'address': {'addressCountry': page['country']},
    }
    return (
        '<html><head><title>' + escape(page['company']) + '</title>'
        '<script type="application/ld+json">' + json.dumps(organization) + '</script></head>'
        '<body><p>' + escape(page['body']) + '</p></body></html>'
    )


def evaluate_page(page):
    from agents.buyer_discovery import candidates, geography
    from agents.supplier_discovery import extraction
    from agents.supplier_qualification.models import Evidence

    buyer = page['side'] == 'buyer'
    url = f"https://{page['host']}.invalid/about"
    fields, retrieved = extraction.extract(fixture_html(page), url, international=buyer)
    source_text = retrieved['text_excerpt']

    if buyer:
        source = Evidence(
            id=page['id'], url=url, kind='independent', observed_at=OBSERVED_AT,
            fields=fields, text=source_text,
        )
        country = fields['country'] or geography.infer_country(source.text, source.url)
        market, market_reason, _ = geography.buyer_market(country)
        try:
            candidate = candidates.from_evidence(source, international=True)
        except ValueError as exc:
            candidate = {}
            role_reason = str(exc)
        else:
            role_reason = 'Uncertain buyer role' if candidate['buyer_type'].startswith('Uncertain') else ''
        quote_values = [candidate.get('demand_excerpt', '')]
    else:
        country = fields['country']
        market = country == 'Pakistan'
        market_reason = '' if market else 'Page did not establish Pakistan'
        # Isolate role and market for separate scores. The production supplier
        # workflow requires both validate() and manufacturer evidence.
        role_reason = extraction.validate({**fields, 'country': 'Pakistan'}, {})
        if not retrieved['manufacturer_claim']:
            role_reason = 'No source evidence of manufacturer capability'
        quote_values = [snippet['quote'] for snippet in retrieved['snippets']]

    role = not role_reason
    accepted = role and market
    expected = {'role': page['role'], 'market': page['market']}
    expected['accepted'] = expected['role'] and expected['market']
    actual = {'role': role, 'market': market, 'accepted': accepted}
    expected_cue = page.get('cue', '')
    cue = expected_cue.casefold()
    grounded_quotes = [quote for quote in quote_values if quote and quote in source_text]
    if expected['accepted'] and (not cue or cue not in source_text.casefold()):
        raise ValueError(f"Fixture {page['id']} has no labeled role cue in its source text")
    supporting_quote = next((quote for quote in grounded_quotes if cue and cue in quote.casefold()), '')
    return {
        'id': page['id'],
        'side': page['side'],
        'expected': expected,
        'actual': actual,
        'observed_country': country,
        'reasons': {'role': role_reason, 'market': market_reason},
        'errors': [field for field, value in actual.items() if value != expected[field]],
        'evidence': {
            'source_url': url,
            'observed_at': OBSERVED_AT,
            'grounded_quote': accepted and bool(grounded_quotes),
            'supports_labeled_role': accepted and bool(supporting_quote),
            'expected_role_cue': expected_cue,
            'excerpt': (supporting_quote or next(iter(grounded_quotes), '')) if accepted else '',
        },
    }


def evaluate_pair(pair):
    from agents.buyer_discovery import storage as buyer_storage
    from agents.supplier_discovery import storage as supplier_storage

    # A fresh database for every pair prevents unrelated records from masking
    # a missed duplicate. Read schemas from production, then use production lookup.
    with closing(sqlite3.connect(':memory:')) as conn:
        conn.row_factory = sqlite3.Row
        existing_name, existing_url, existing_email = pair['existing']
        name, url, email = pair['candidate']
        if pair['side'] == 'buyer':
            conn.execute('CREATE TABLE buyers(id INTEGER PRIMARY KEY, name TEXT)')
            conn.executescript(buyer_storage.SCHEMA.read_text(encoding='utf-8'))
            conn.execute(
                'INSERT INTO buyer_discovery_leads(company,name_key,website,domain,email,discovered_at,updated_at) '
                'VALUES (?,?,?,?,?,?,?)',
                (existing_name, buyer_storage.key(existing_name), existing_url,
                 buyer_storage.domain(existing_url), existing_email, OBSERVED_AT, OBSERVED_AT),
            )
            matches = buyer_storage.duplicates(conn, {'company': name, 'website': url, 'email': email})
        else:
            conn.execute('CREATE TABLE vendors(id INTEGER PRIMARY KEY, name TEXT, website TEXT, email TEXT)')
            schema = Path(supplier_storage.__file__).with_name('schema.sql')
            conn.executescript(schema.read_text(encoding='utf-8'))
            conn.execute(
                'INSERT INTO discovery_leads(company,name_key,website,domain,email,source_type,discovered_at,updated_at) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (existing_name, supplier_storage.key(existing_name), existing_url,
                 supplier_storage.domain(existing_url), existing_email, 'Benchmark fixture', OBSERVED_AT, OBSERVED_AT),
            )
            matches = supplier_storage.matches(
                conn, {'company': name, 'website': url, 'email': email, 'domain': supplier_storage.domain(url)}
            )
    return {
        'id': pair['id'],
        'side': pair['side'],
        'expected_duplicate': pair['same_entity'],
        'actual_duplicate': bool(matches),
        'matches': matches,
    }


def rate(numerator, denominator):
    return {
        'numerator': numerator,
        'denominator': denominator,
        'rate': round(numerator / denominator, 4) if denominator else None,
    }


def classify_summary(pages, field):
    correct = sum(row['actual'][field] == row['expected'][field] for row in pages)
    truth_positive = sum(row['expected'][field] for row in pages)
    predicted_positive = sum(row['actual'][field] for row in pages)
    true_positive = sum(row['expected'][field] and row['actual'][field] for row in pages)
    return {
        'accuracy': rate(correct, len(pages)),
        'precision': rate(true_positive, predicted_positive),
        'recall': rate(true_positive, truth_positive),
    }


def duplicate_summary(pairs):
    truth_positive = sum(row['expected_duplicate'] for row in pairs)
    predicted_positive = sum(row['actual_duplicate'] for row in pairs)
    true_positive = sum(row['expected_duplicate'] and row['actual_duplicate'] for row in pairs)
    return {
        'cases': len(pairs),
        'precision': rate(true_positive, predicted_positive),
        'recall': rate(true_positive, truth_positive),
        'false_positives': predicted_positive - true_positive,
        'false_negatives': truth_positive - true_positive,
    }


def summarize(pages, pairs):
    expected_eligible = [page for page in pages if page['expected']['accepted']]
    predicted_eligible = [page for page in pages if page['actual']['accepted']]
    return {
        'role_classification': classify_summary(pages, 'role'),
        'market_eligibility': classify_summary(pages, 'market'),
        'lead_acceptance': classify_summary(pages, 'accepted'),
        'evidence': {
            'grounded_excerpt_on_emitted_leads': rate(
                sum(page['evidence']['grounded_quote'] for page in predicted_eligible), len(predicted_eligible)
            ),
            # Count false negatives in the denominator: rejection of hard
            # cases should not improve apparent quality.
            'grounded_role_support_on_labeled_eligible_pages': rate(
                sum(page['evidence']['supports_labeled_role'] for page in expected_eligible), len(expected_eligible)
            ),
        },
        'duplicates': duplicate_summary(pairs),
    }


def main():
    corpus = json.loads(CORPUS.read_text(encoding='utf-8'))
    pages = [evaluate_page(page) for page in corpus['pages']]
    pairs = [evaluate_pair(pair) for pair in corpus['duplicate_pairs']]
    summaries = {'all': summarize(pages, pairs)}
    for side in ('supplier', 'buyer'):
        summaries[side] = summarize(
            [page for page in pages if page['side'] == side],
            [pair for pair in pairs if pair['side'] == side],
        )
    print(json.dumps({
        'corpus': corpus['description'],
        'scope': 'Deterministic post-fetch role and market gates without optional query filters, in-memory lead-pair lookup',
        'summary': summaries,
        'pages': pages,
        'duplicate_pairs': pairs,
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    require_offline_mode()
    sys.addaudithook(block_network)
    main()
