"""Lead quality fixes found by the 2026-12-02 live runs: company names, directory pages, city, search locale,
buyer queries and industry tags. All offline; HTML fixtures are modelled on the real pages that went wrong."""
import asyncio
import json

import pytest
from test_discovery import database, mock_duckduckgo  # noqa: F401  (fixtures)
from agents.buyer_discovery import candidates, providers as buyer_providers, storage as buyer_storage
from agents.supplier_discovery import providers as supplier_providers, workflow
from agents.supplier_discovery.extraction import (decode_body, extract, name_from_title, page_exclusion, url_exclusion, validate)
from agents.supplier_qualification.models import Evidence

BODY = '<p>We manufacture corrugated cartons and packaging boxes in Pakistan. Lahore factory.</p>'


def page(head, body=BODY):
    return '<html><head>%s</head><body>%s</body></html>' % (head, body)


# ---- 1. Company names ----
@pytest.mark.parametrize(('title', 'url', 'expected'), [
    ('Khatri Packages &amp;amp; Carton Boxes', 'https://khatripackages.pk/', 'Khatri Packages & Carton Boxes'),
    ('CAP Industries - Leading Corrugated Box Manufacturer in Lahore', 'https://capindustries.pk/', 'CAP Industries'),
    ('Contact / NFPC', 'https://nfpc.pk/contact', 'NFPC'),
    ('Home | Acme Packages Pvt Ltd', 'https://acmepackages.pk/', 'Acme Packages Pvt Ltd'),
    ('Welcome to Delta Cartons', 'https://deltacartons.pk/', 'Delta Cartons'),
    ('Packaging Manufacturer|Deals in all kinds of Packages', 'https://packvision.pk/', ''),
    ('Category wise Listing', 'https://example.pk/', ''),
    ('Home', 'https://example.pk/', ''),
    ('Packvision | Packaging Manufacturer | Deals in all kinds of Packages', 'https://packvision.pk/', 'Packvision'),
])
def test_company_name_from_title(title, url, expected):
    assert name_from_title(title, url) == expected


def test_schema_org_then_og_site_name_then_title():
    schema = '<script type="application/ld+json">{"@type":"Organization","name":"Schema Boxes Ltd"}</script>'
    og = '<meta property="og:site_name" content="Og Boxes">'
    title = '<title>Title Boxes | tagline</title>'
    assert extract(page(schema + og + title), 'https://x.pk/')[0]['company'] == 'Schema Boxes Ltd'
    assert extract(page(og + title), 'https://x.pk/')[0]['company'] == 'Og Boxes'
    data = extract(page(title), 'https://x.pk/')[0]
    assert data['company'] == 'Title Boxes' and data['name_source'] == 'title'


def test_original_title_kept_as_evidence_and_entities_unescaped():
    head = '<title>Khatri Packages &amp;amp; Carton Boxes | Best Cartons</title>'
    data, evidence = extract(page(head), 'https://khatripackages.pk/')
    assert data['company'] == 'Khatri Packages & Carton Boxes'
    assert '&amp' not in data['company']
    assert data['page_title'].startswith('Khatri Packages') and evidence['fields']['page_title'] == data['page_title']


def test_accented_name_survives_when_bytes_are_decoded_with_the_declared_charset():
    raw = '<html><head><meta charset="iso-8859-1"><title>Italé Foods S.r.l.</title></head><body>x</body></html>'.encode('latin-1')
    assert 'Ital�' not in decode_body(raw, 'text/html; charset=ISO-8859-1')
    assert 'Italé Foods' in decode_body(raw, 'text/html')       # found through the meta tag
    assert 'Italé Foods' in decode_body(raw, '')                # cp1252 fallback when UTF-8 fails
    utf8 = 'Italé Foods'.encode('utf-8')
    assert decode_body(utf8, 'text/html') == 'Italé Foods'
    data = extract(page('<title>ItalÃ© Foods S.r.l.</title>'), 'https://italefoods.it/')[0]
    assert data['company'] == 'Italé Foods S.r.l.'               # UTF-8 read as Windows-1252 is repaired


# ---- 2. Directory / listing / aggregator pages ----
@pytest.mark.parametrize('url', [
    'https://www.listcompany.org/Carton_Box.html', 'https://sialkotmade.com/products', 'https://ebizpk.com/x',
    'https://qatarfactories.qa/listings/acme', 'https://deutsche-exportdatenbank.de/', 'https://fmcguae.com/category/food/',
    'https://revenuebase.ai/company/x', 'https://app.ensun.io/search', 'https://acme.pk/directory/lahore',
    'https://acme.pk/search?q=boxes', 'https://www.google.com/maps/place/example',
    'https://maps.app.goo.gl/example', 'https://www.yelp.com/biz/example'])
def test_url_exclusion(url):
    assert url_exclusion(url)


def test_normal_company_url_not_excluded():
    assert url_exclusion('https://khatripackages.pk/about-us') == ''


def test_title_and_many_outbound_links_exclude_the_page():
    assert page_exclusion('https://x.pk/', title='Top 100 Packaging Companies in Pakistan')
    assert page_exclusion('https://x.pk/', title='Packaging companies in Lahore')
    assert page_exclusion('https://x.pk/', title='Packvision | Packaging Manufacturer') == ''
    many = {'company%d.com' % i for i in range(40)}
    assert 'listing' in page_exclusion('https://x.pk/', outbound_hosts=many)
    assert page_exclusion('https://x.pk/', outbound_hosts={'facebook.com', 'linkedin.com', 'x.pk'}) == ''


def test_extract_flags_listing_page_and_validate_rejects_it():
    links = ''.join('<a href="https://company%d.com/">Company %d</a>' % (i, i) for i in range(35))
    html = page('<title>Pakistan Packaging Suppliers</title>', BODY + links)
    data, _ = extract(html, 'https://suppliers.pk/')
    assert 'page_exclusion' in data
    assert validate(data, {}).startswith('Directory or listing page')
    clean = extract(page('<title>Khatri Packages</title>'), 'https://khatripackages.pk/')[0]
    assert 'page_exclusion' not in clean and validate(clean, {}) == ''


def buyer_evidence(html, url, **kw):
    fields, source = extract(html, url, international=True)
    return Evidence(id='page-1', url=url, kind='independent', observed_at='2026-12-02', fields=fields, text=source['text_excerpt'])


def test_buyer_candidate_from_listing_page_is_refused_with_reason():
    html = page('<title>Top 100 Food Companies in Germany</title>', '<p>Food manufacturing companies in Germany.</p>')
    with pytest.raises(ValueError, match='Directory or listing page'):
        candidates.from_evidence(buyer_evidence(html, 'https://listing.example/'), international=True)
    with pytest.raises(ValueError, match='Directory or listing page'):
        candidates.from_evidence(buyer_evidence(page('<title>Acme</title>', 'Food manufacturer'), 'https://qatarfactories.qa/listings/acme'), international=True)


def test_buyer_job_report_records_exclusion_reason(monkeypatch, tmp_path):
    from agents.buyer_discovery import jobs
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    buyer_storage.migrate()
    html = page('<title>Category wise Listing</title>', '<p>Food manufacturer in Germany</p>')
    async def fake(scope, seeds):
        return {'evidence': [buyer_evidence(html, 'https://fmcguae.com/category/food/')], 'errors': [], 'metrics': {'pages_attempted': 1, 'pages_retrieved': 1}}
    monkeypatch.setattr(jobs, 'execute', fake)
    monkeypatch.setattr(jobs, 'blockers', lambda p: [])
    monkeypatch.setattr(jobs, 'usage_status', lambda: {'used': 0, 'limit': 20})
    with buyer_storage.connection() as c:
        job = c.execute("INSERT INTO buyer_discovery_jobs(trigger_type,actor,status,stage,filters,created_at) VALUES('t','QA','Queued','Queued','{}',?)", (buyer_storage.now(),)).lastrowid
    jobs.run_job(job, {'country': 'Germany', 'international': True})
    with buyer_storage.connection() as c:
        report = json.loads(c.execute('SELECT payload FROM buyer_discovery_job_reports WHERE job_id=?', (job,)).fetchone()[0])
        assert c.execute('SELECT count(*) FROM buyer_discovery_leads').fetchone()[0] == 0
    assert 'Directory or listing page' in report['decisions'][0]['reason']


def test_buyer_search_results_on_aggregators_are_rejected_in_report(monkeypatch, tmp_path):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    buyer_storage.migrate()
    async def search(filters, query_override=None, **kw):
        return query_override, [{'url': 'https://ensun.io/search/food', 'title': 'Food makers', 'snippet': 'x'}]
    monkeypatch.setattr(buyer_providers, 'duckduckgo_search', search)
    monkeypatch.setattr(buyer_providers, 'usage_status', lambda: {'used': 0, 'limit': 20})
    _, _, metrics = asyncio.run(buyer_providers.research_buyer({'max_queries': 1, 'source_policy': 'public', 'country': 'Germany'}, search_enabled=True))
    assert 'Directory or listing page' in metrics['sources_rejected'][0]['reason']


def test_restricted_listing_seeds_are_rejected_before_crawling():
    _, errors, metrics = asyncio.run(buyer_providers.research_buyer(
        {'source_policy': 'public', 'country': 'USA', 'max_pages': 3},
        seed_urls=['https://www.google.com/maps/place/example', 'https://www.yelp.com/biz/example']))
    assert not errors
    assert metrics['pages_attempted'] == 0
    assert len(metrics['sources_rejected']) == 2
    assert all('Directory or listing page' in item['reason'] for item in metrics['sources_rejected'])


# ---- 3. Supplier city ----
def test_city_comes_from_the_page_not_the_query_or_list_order():
    body = '<p>Packaging boxes and cartons manufacturer, Pakistan.</p><address>Plot 5, Industrial Area, Islamabad</address><p>Also serving Karachi.</p>'
    data = extract(page('<title>Margalla Boxes</title>', body), 'https://margallaboxes.pk/')[0]
    assert data['city'] == 'Islamabad'
    # No address block: the most mentioned city wins, not the first city in the built-in list.
    text = '<p>Packaging manufacturer in Rawalpindi. Our Rawalpindi plant. Delivery to Karachi. Pakistan</p>'
    assert extract(page('<title>Pindi Boxes</title>', text), 'https://pindiboxes.pk/')[0]['city'] == 'Rawalpindi'


def candidate(city):
    data = {'company': 'Margalla Boxes', 'website': 'https://margallaboxes.pk/', 'city': city, 'country': 'Pakistan', 'products': ['boxes'], 'email': '', 'phone': ''}
    return {'data': data, 'evidence': {'manufacturer_claim': True, 'text_excerpt': 'boxes'}, 'url': 'https://margallaboxes.pk/', 'accessed_at': 'x'}


def run_validation(monkeypatch, candidate, filters):
    skipped = []
    monkeypatch.setattr(workflow, 'stage', lambda *a, **k: None)
    monkeypatch.setattr(workflow, 'attempt', lambda job, url, status, reason, *a: skipped.append(reason))
    return workflow.validation({'job_id': 1, 'candidates': [candidate], 'filters': filters}), skipped


def test_query_city_is_only_a_fallback_when_page_names_none(monkeypatch):
    accepted, skipped = run_validation(monkeypatch, candidate(''), {'city': 'Karachi'})
    assert accepted['candidates'][0]['data']['city'] == 'Karachi' and not skipped
    accepted, skipped = run_validation(monkeypatch, candidate('Islamabad'), {'city': 'Karachi'})
    assert not accepted['candidates'] and skipped == ['Does not match city filter']  # never relabelled as Karachi


def supplier_candidate(body, address_country=None):
    organization = {'@type': 'Organization', 'name': 'Ravi Packaging Works'}
    if address_country is not None:
        organization['address'] = {'@type': 'PostalAddress', 'addressCountry': address_country}
    head = '<script type="application/ld+json">' + json.dumps(organization) + '</script>'
    url = 'https://ravi-packaging.invalid/about'
    data, evidence = extract(page(head, f'<p>{body}</p>'), url)
    return {'data': data, 'evidence': evidence, 'url': url, 'accessed_at': '2026-12-03'}


@pytest.mark.parametrize(('body', 'address_country', 'expected'), [
    ('We resell corrugated cartons made by packaging manufacturers in Karachi, Pakistan. We do not make them ourselves.',
     'Pakistan', False),
    ('We work with a carton manufacturer in Karachi, Pakistan. We make ordering easy.',
     'Pakistan', False),
    ('Our factory in Dhaka manufactures corrugated cartons. We export to Pakistan.',
     'Bangladesh', False),
    ('We manufacture corrugated cartons at our factory in Dhaka, Bangladesh. We export to Pakistan.',
     None, False),
    ('We manufacture corrugated cartons at our factory in Dhaka. We ship to Karachi, Pakistan.',
     None, False),
    ('Our sales office is in Karachi, Pakistan. We manufacture corrugated cartons at our factory in Dhaka, Bangladesh.',
     'Pakistan', False),
    ('We manufacture corrugated cartons in Lahore, Pakistan. We also export and distribute our own boxes.',
     None, True),
    ('We manufacture corrugated cartons in Lahore, Pakistan. Our factory in Dhaka, Bangladesh produces boxes.',
     'Bangladesh', True),
    ('Our factory manufactures kraft paper bags. Contact our office for prices.',
     None, False),
    ('We manufacture corrugated cartons at our factory.',
     'PK', True),
    ('We manufacture corrugated cartons for export.',
     {'@type': 'Country', 'name': 'Pakistan'}, True),
    ('ہم پاکستان میں نالیدار گتے کے ڈبے تیار کرتے ہیں۔',
     {'@type': 'Country', 'identifier': 'PK'}, True),
], ids=['reseller', 'partner-manufacturer', 'structured-foreign-address', 'export-destination', 'shipping-destination-city',
        'pakistani-office-foreign-factory', 'pakistani-maker-exporter', 'multiple-facilities',
        'unknown-facility', 'structured-iso-code', 'structured-country-object', 'urdu-manufacturing'])
def test_supplier_workflow_requires_pakistani_manufacturing_evidence(monkeypatch, body, address_country, expected):
    result, skipped = run_validation(monkeypatch, supplier_candidate(body, address_country), {})
    assert bool(result['candidates']) == expected, skipped
    if expected:
        assert result['candidates'][0]['data']['country'] == 'Pakistan'
        assert result['candidates'][0]['evidence']['manufacturer_claim']
    else:
        assert len(skipped) == 1 and skipped[0]


def test_buyer_international_extraction_preserves_structured_country():
    organization = {'@type': 'Organization', 'name': 'Birch Foods GmbH',
                    'address': {'addressCountry': {'@type': 'Country', 'name': 'Germany'}, 'addressLocality': 'Berlin'}}
    head = '<script type="application/ld+json">' + json.dumps(organization) + '</script>'
    evidence = buyer_evidence(page(head, '<p>Food manufacturer in Germany. We export to Pakistan.</p>'),
                              'https://birch-foods.invalid/')
    found = candidates.from_evidence(evidence, international=True)
    assert found['country'] == 'Germany' and found['city'] == 'Berlin'


# ---- 4. Search locale ----
@pytest.mark.parametrize(('country', 'locale'), [('UAE', 'ae-en'), ('Saudi Arabia', 'sa-en'), ('Qatar', 'qa-en'), ('Kuwait', 'kw-en'),
                                                 ('Bahrain', 'bh-en'), ('Oman', 'om-en'), ('USA', 'us-en'), ('Germany', 'de-de'),
                                                 ('Netherlands', 'nl-nl'), ('France', 'fr-fr'), ('Italy', 'it-it'), ('Spain', 'es-es'),
                                                 ('Poland', 'pl-pl'), ('Malta', 'wt-wt'), ('Pakistan', 'wt-wt')])
def test_buyer_locale_per_country(country, locale):
    assert buyer_providers.locale_for(country) == locale


def kl_values(requests):
    return [r.url.params['kl'] for r in requests if r.url.path == '/search.json']


def test_supplier_search_keeps_pakistan_locale_and_buyer_passes_its_own(database, monkeypatch):
    requests = mock_duckduckgo(monkeypatch)
    # Only the adapter behind the installed MockTransport receives a fake credential.
    monkeypatch.setattr(supplier_providers, 'credential', lambda: 'isolated-fake-search-token')
    asyncio.run(supplier_providers.duckduckgo_search({'product': 'carton'}))
    asyncio.run(supplier_providers.duckduckgo_search({'product': 'carton'}, query_override='food manufacturer Germany', region='de-de'))
    asyncio.run(supplier_providers.duckduckgo_search({'product': 'carton'}, query_override='food manufacturer Germany', region='us-en'))
    assert kl_values(requests) == ['pk-en', 'de-de', 'us-en']   # the locale is part of the saved-result key


def test_buyer_research_asks_search_for_the_target_country_locale(monkeypatch, tmp_path):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    buyer_storage.migrate()
    seen = []
    async def search(filters, query_override=None, **kw):
        seen.append(kw.get('region')); return query_override, []
    monkeypatch.setattr(buyer_providers, 'duckduckgo_search', search)
    monkeypatch.setattr(buyer_providers, 'usage_status', lambda: {'used': 0, 'limit': 20})
    asyncio.run(buyer_providers.research_buyer({'country': 'UAE', 'max_queries': 1, 'source_policy': 'public'}, search_enabled=True))
    assert seen == ['ae-en']


# ---- 5. Buyer queries ----
def test_buyer_queries_start_from_buyer_segments_and_exclude_sellers():
    queries = buyer_providers.queries_for({'country': 'Germany', 'max_queries': 3, 'product': 'corrugated cartons', 'industry': 'bulk packaging buyers'})
    heads = [q.split(' -"')[0] for q in queries]
    assert heads[0].startswith('food manufacturer') and heads[1].startswith('e-commerce brand') and heads[2].startswith('3PL fulfillment center')
    for query, head in zip(queries, heads):
        assert 'Germany' in head and 'importer' not in head and 'corrugated' not in head
        assert '-"packaging manufacturer"' in query and '-"packaging supplier"' in query
        assert len(query) <= 600


def test_every_query_respects_keywords_and_buyer_type():
    queries = buyer_providers.queries_for({'country': 'Qatar', 'max_queries': 2, 'keywords': 'halal organic', 'buyer_type': 'FMCG distributor'})
    assert all('halal organic' in q for q in queries)
    assert queries[0].startswith('FMCG distributor')
    one = buyer_providers.queries_for({'country': 'Qatar', 'max_queries': 1, 'keywords': 'halal'})
    assert len(one) == 1 and 'halal' in one[0]


def test_excluded_industries_are_added_to_the_seller_exclusions():
    query = buyer_providers.queries_for({'country': 'Kuwait', 'excluded_industries': ['printing']})[0]
    assert '-"printing"' in query


# ---- 6. Industry tags ----
def evidence_from(text, url='https://x.example/'):
    return Evidence(id='p', url=url, kind='independent', observed_at='2026-12-02', text=text,
                    fields={'company': 'Fixture Co', 'website': url, 'country': 'Germany'})


@pytest.mark.parametrize(('text', 'industry'), [
    ('Our cosmetics and personal care brand makes skincare and beauty products. We use food-grade ingredients. Cosmetics manufacturer.', 'cosmetics'),
    ('Pharma company producing pharmaceutical tablets and medicines.', 'pharmaceutical'),
    ('We manufacture consumer electronics and electronic gadgets.', 'electronics'),
    ('Beverage producer bottling juices, soft drinks and bottled water.', 'beverages'),
    ('Food manufacturer of snacks, biscuits and bakery goods.', 'food'),
    ('Leading FMCG distribution across fast moving consumer goods.', 'fmcg'),
])
def test_industry_chosen_by_strongest_evidence(text, industry):
    assert candidates.from_evidence(evidence_from(text))['industry'] == industry


def test_export_database_text_is_not_tagged_textile_when_food_dominates():
    text = 'Food manufacturers, food producers, snacks and dairy exporters. One textile company is also listed. Food export.'
    assert candidates.from_evidence(evidence_from(text))['industry'] == 'food'


def test_3pl_is_not_a_packaging_wholesaler():
    text = ('We are a third-party logistics provider. Our fulfillment centers offer warehousing, pick and pack and e-commerce fulfillment. '
            'We also buy wholesale packaging for our clients.')
    result = candidates.from_evidence(evidence_from(text), international=True)
    assert result['buyer_type'] == '3PL fulfillment center' and result['industry'] == 'fulfillment and logistics'
    assert result['buyer_type'] != 'Packaging wholesaler'
    importer = candidates.from_evidence(evidence_from('We are an importer of corrugated boxes for the retail trade.'), international=True)
    assert importer['buyer_type'] == 'Packaging importer'
