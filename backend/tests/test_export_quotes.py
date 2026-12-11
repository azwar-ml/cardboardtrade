import asyncio
import json
from datetime import date
from decimal import Decimal
import sqlite3

import pytest

from agents.export_quotes import api, migration
from agents.export_quotes.pricing import FreightQuote, SalesDraft, calculate, freight_amounts
from agents.buyer_discovery.candidates import from_evidence
from agents.buyer_discovery.providers import queries_for
from agents.buyer_discovery.geography import buyer_market
from agents.supplier_discovery.extraction import extract
from agents.supplier_qualification.models import Evidence


def freight(**overrides):
    shipment = dict(origin='Karachi', destination_country='Germany', destination='Hamburg',
                    delivery_location='London', named_place='London', product='Cartons',
                    quantity=100, cartons=100, length_cm=100, width_cm=20, height_cm=10,
                    gross_kg=500, shipment_date='2099-12-01', mode='sea_lcl', incoterm='DAP')
    shipment.update(overrides.pop('shipment', {}))
    return FreightQuote(**dict(provider_id=1, shipment=shipment, basis='weight_measure',
                               rate='50', currency='USD', source_kind='provider_quoted',
                               source='Fixture evidence', quoted_at='2025-01-01',
                               valid_until='2099-12-01', freight_payer='seller') | overrides)


@pytest.mark.parametrize('mode,basis,options,amount', [
    ('sea_lcl', 'weight_measure', {}, '100'),
    ('sea_lcl', 'cbm', {}, '100'),
    ('sea_lcl', 'metric_ton', {}, '25'),
    ('sea_fcl', 'container', {'shipment': {'container_type': '40HC', 'containers': 2}}, '100'),
    ('air', 'actual_kg', {}, '25000'),
    ('express', 'chargeable_kg', {'volumetric_divisor': 2000}, '50000'),
    ('inland', 'route', {}, '50'),
])
def test_freight_bases(mode, basis, options, amount):
    shipment = options.get('shipment', {}) | {'mode': mode}
    options = options | {'shipment': shipment}
    totals = freight_amounts(freight(basis=basis, **options))
    assert totals['base'] == Decimal(amount)
    assert totals['per_ton'] == Decimal(amount) * 2
    assert totals['per_kg'] == Decimal(amount) / 500


def draft(margin=10, **overrides):
    return SalesDraft(**(dict(shortlist_id=1, freight_id=2, currency='USD', margin=margin,
        supplier={'supplier':'Fixture supplier','source':'Written fixture quotation',
                  'currency':'USD','unit_price':'9','moq':100,'valid_until':'2099-12-01'}) | overrides))


@pytest.mark.parametrize(('country', 'location', 'accepted'), [
    ('US', '14 Wharf Road, New York, USA', True),
    ('United States', '14 Wharf Road, New York', True),
    ('Germany', '14 Wharf Road, New York', False),
    ('US', '14 Wharf Road, New York, Germany', False),
    ('US', '14 Wharf Road, Boston, US', False),
    ('US', '16 Wharf Road, New York, US', False),
    ('US', 'New York, US', False),
])
def test_freight_destination_must_match_reviewed_buyer_delivery_point(country, location, accepted):
    shipment = freight(shipment={'destination_country': country, 'delivery_location': location,
                                 'named_place': '14 Wharf Road, New York, US'}).shipment
    if accepted:
        api.verify_destination('14 Wharf Road, New York, United States of America', shipment)
    else:
        with pytest.raises(api.HTTPException, match='must match the approved buyer requirement') as error:
            api.verify_destination('14 Wharf Road, New York, United States of America', shipment)
        assert error.value.status_code == 409


@pytest.mark.parametrize('named_place', ['14 Wharf Road, Boston, US', '14 Wharf Road, New York, Germany', 'New York, US'])
def test_incoterm_named_place_must_match_reviewed_buyer_delivery_point(named_place):
    shipment = freight(shipment={'destination_country': 'USA', 'delivery_location': '14 Wharf Road, New York',
                                 'named_place': named_place}).shipment
    with pytest.raises(api.HTTPException, match=r'(?i)named place') as error:
        api.verify_destination('14 Wharf Road, New York, US', shipment)
    assert error.value.status_code == 409


@pytest.mark.parametrize('margin,expected', [(7,'1075.27'), (10,'1111.12'), (12,'1136.37')])
def test_margin(margin, expected):
    result = calculate(draft(margin), freight())
    assert result['total_seller_cost'] == Decimal(1000)
    assert result['selling_price'] == Decimal(expected)


def test_fx_markup_and_incoterm():
    quote = freight(shipment={'incoterm': 'FOB'}, freight_payer='buyer')
    assert freight_amounts(quote)['seller'] == 0
    assert freight_amounts(quote)['buyer'] == 100
    result = calculate(draft(method='markup', currency='PKR', fx={
        'usd_to_pkr': '280', 'source':'Fixture FX','observed_on':'2025-01-01','valid_until':'2099-12-01'
    }), quote)
    assert result['selling_price'] == Decimal(277200)
    with pytest.raises(ValueError, match='assigns freight'):
        freight(shipment={'incoterm': 'FOB'})


def test_additive_backup_preserves_existing_rows(tmp_path):
    path = tmp_path / 'fixture.db'
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE existing(v BLOB); INSERT INTO existing VALUES(x'00b1');")
    backup = migration.migrate(path)
    for filename in (backup, path):
        with sqlite3.connect(filename) as db:
            assert db.execute('SELECT * FROM existing').fetchall() == [(b'\x00\xb1',)]
    assert migration.migrate(path) is None


def test_freight_review_gates_and_audit(tmp_path, monkeypatch):
    path = tmp_path / 'trade.db'
    with sqlite3.connect(path):
        pass
    migration.migrate(path)
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    actor = {'id': 1, 'role': 'admin'}
    provider = api.Provider(legal_name='Fixture carrier', website='https://carrier.example',
                            services=['Sea'], routes=['Karachi to London'],
                            evidence='Fixture business register', quotation_method='Manual')
    saved = api.add_provider(provider, actor)
    assert api.add_provider(provider, actor)['id'] == saved['id']
    quote = api.add_freight(freight(provider_id=saved['id']), actor)
    verify = api.Decision(action='verify', reason='Compared written source')
    with pytest.raises(api.HTTPException) as error:
        api.review('freight', quote['id'], verify, actor)
    assert error.value.status_code == 409
    api.review('provider', saved['id'], api.Decision(action='approve', reason='Reviewed register'), actor)
    verified = api.review('freight', quote['id'], verify, actor)
    assert verified['rate_status'] == 'Verified current'
    assert [entry['action'] for entry in verified['history']] == ['Created', 'Verified']
    expired = api.add_freight(freight(provider_id=saved['id'], valid_until=date(2025, 1, 1)), actor)
    assert expired['rate_status'] == 'Expired'
    request = api.add_request(freight(shipment={'destination':'Bristol'}).shipment, actor)
    assert request['rate_status'] == 'QUOTE_REQUIRED'


def test_international_page_extracts_evidence_without_confirming_intent():
    url = 'https://buyer.example'
    html = """<script type="application/ld+json">{"@type":"Organization","name":"Fixture Trading",
      "address":{"addressCountry":"GB","addressLocality":"London"}}</script>
      <a href="/contact">Contact our team</a><p>We are an importer of corrugated boxes.</p>"""
    fields, source = extract(html, url, international=True)
    candidate = from_evidence(Evidence(id='page-1', url=url, kind='independent',
                                      observed_at='2025-01-01', fields=fields, text=source['text_excerpt']),
                              international=True)
    assert buyer_market(candidate['country']) == (True, '', 'GB')  # UK added by owner decision D-038
    assert fields['contact_url'] == 'https://buyer.example/contact'
    assert candidate['buyer_type'] == 'Packaging importer'
    assert 'unverified' in candidate['relevance']
    assert 'importer' not in queries_for({'country':'Germany', 'international':True})[0].split(' -"')[0]


def test_sales_approval_requires_current_verified_freight(tmp_path, monkeypatch):
    from agents.operations import api as operations
    from agents.buyer_matching import storage

    path = tmp_path / 'trade.db'
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, active INTEGER);
            INSERT INTO users VALUES(1, 'admin', 1);
        """)
    migration.migrate(path)
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    operations.migrate()
    with storage.connection() as db:
        for agent, payload in (
            ('pricing', '{"minimum_margin": 7}'),
            ('compliance', '{"quote_authorization": "Allow"}'),
        ):
            db.execute("""INSERT INTO ops_policy_versions(agent,payload,actor_id,created_at)
                          VALUES(?,?,1,'2025-01-01')""", (agent, payload))
    monkeypatch.setattr(api, 'valid_shortlist', lambda *_: 1)
    actor = {'id': 1, 'role': 'admin'}
    provider = api.add_provider(api.Provider(
        legal_name='Fixture carrier', website='https://carrier.example', services=['Sea'],
        routes=['Karachi to London'], evidence='Fixture public registry', quotation_method='Manual'), actor)
    approve = api.Decision(action='approve', reason='Compared source records')
    api.review('provider', provider['id'], approve, actor)
    quote = api.add_freight(freight(provider_id=provider['id'], charges=[DELIVERY]), actor)
    sales = api.add_sales(draft(freight_id=quote['id']), actor)
    assert sales['blockers'] == ['QUOTE_REQUIRED']
    with pytest.raises(api.HTTPException) as error:
        api.review('sales', sales['id'], approve, actor)
    assert error.value.status_code == 409
    api.review('freight', quote['id'], api.Decision(action='verify', reason='Reviewed original quote'), actor)
    approved = api.review('sales', sales['id'], approve, actor)
    assert approved['pricing_approved'] is True
    api.review('provider', provider['id'], api.Decision(action='reject', reason='Evidence invalidated'), actor)
    assert api.record('sales', sales['id'], actor)['blockers'] == ['QUOTE_REQUIRED']


def test_authorization_and_country_filters(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from agents.buyer_discovery import api as discovery, storage

    path = tmp_path / 'trade.db'
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE buyers(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, email TEXT, role TEXT, active INTEGER);
            CREATE TABLE sessions(token TEXT, user_id INTEGER, expires_at TEXT);
            INSERT INTO users VALUES(1,'Sales','sales@example.invalid','sales',1);
            INSERT INTO sessions VALUES('4c5dc9b7708905f77f5e5d16316b5dfb425e68cb326dcd55a860e90a7707031e',1,'2099-01-01');
        """)
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    migration.migrate(path)
    storage.migrate()
    with storage.connection() as db:
        for country, industry in [('UK','Packaging trade'), ('Canada','Food')]:
            storage.save_lead(db, {'company':country + ' Fixture', 'country':country,
                'industry':industry, 'website':f'https://{country.lower()}.example'},
                country, 'fixture', [])
    app = FastAPI()
    app.include_router(api.router)
    app.include_router(discovery.router)
    client = TestClient(app)
    assert client.get('/api/v1/export-quotes/summary').status_code == 401
    client.cookies.set('cp_session', 'test-token')
    assert client.get('/api/v1/export-quotes/summary').status_code == 403
    response = client.get('/api/v1/buyer-discovery/leads', params={'country':'uk','industry':'packaging'})
    assert response.status_code == 200
    assert [row['country'] for row in response.json()['items']] == ['UK']


def test_crawl_failure_is_reported_without_creating_evidence(monkeypatch, tmp_path):
    from agents.buyer_discovery import providers

    monkeypatch.setenv('CRAWLEE_STORAGE_DIR', str(tmp_path))
    monkeypatch.setattr(providers, 'configuration', lambda: {'source_policy':'public', 'allowed_domains':[]})
    monkeypatch.setattr(providers, 'stage', lambda *_: None)
    monkeypatch.setattr(providers, 'snapshot', lambda *_: None)

    async def blocked(*_):
        raise ValueError('Robots policy denied access')

    monkeypatch.setattr(providers, 'permitted_page', blocked)
    evidence, errors, report = asyncio.run(providers.research_buyer(
        {'international':True}, ['https://blocked.example'], search_enabled=False))
    assert evidence == []
    assert report['pages_attempted'] == 1
    assert report['pages_retrieved'] == 0
    assert errors and report['sources_rejected']


def test_searxng_adapter_uses_configured_instance_without_serpapi(monkeypatch):
    import httpx
    from agents.buyer_discovery import providers, control

    monkeypatch.setenv('BUYER_DISCOVERY_SEARXNG_URL', 'https://search.example/private')
    monkeypatch.setenv('BUYER_DISCOVERY_LIVE_ENABLED', '1')
    scope = {'provider':'searxng', 'international':True, 'country':'Germany',
             'industry':'Packaging', 'source_policy':'public'}
    monkeypatch.setattr(control, 'configuration', lambda: {'search_configured':False})
    monkeypatch.setattr(control, 'usage_status', lambda: {'paused_reason':'Quota exhausted', 'used':1, 'limit':1})
    assert control.blockers(scope) == []

    def response(request):
        assert request.url.host == 'search.example'
        assert request.url.path == '/private/search'
        assert request.url.params['format'] == 'json'
        assert request.url.params['q'] == 'Germany corrugated packaging'
        return httpx.Response(200, json={'results': [
            {'url':'https://buyer.example', 'title':'Fixture buyer', 'content':'Fixture snippet'},
            {'url':'file:///example', 'title':'Rejected URL'},
        ]})

    client = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, 'AsyncClient', lambda **kwargs: client(
        transport=httpx.MockTransport(response), **kwargs))
    assert asyncio.run(providers.searxng_search('Germany corrugated packaging')) == [
        {'url':'https://buyer.example', 'title':'Fixture buyer', 'snippet':'Fixture snippet'}
    ]


# --- Review round 2026-11-29: additional charge currency, destination market, audit index ---

FX_PKR = {'usd_to_pkr': '280', 'source': 'Fixture FX', 'observed_on': '2025-01-01', 'valid_until': '2099-12-01'}


def extra(amount, currency=None):
    charge = dict(key='pallets', description='Pallets', category='origin_handling', payer='seller', amount=amount)
    return charge | ({'currency': currency} if currency else {})


def test_additional_charge_without_currency_keeps_old_behaviour():
    result = calculate(draft(additional_charges=[extra('10')]), freight())
    assert result['additional'] == Decimal('10.00') and result['total_seller_cost'] == Decimal('1010.00')


def test_additional_charge_in_other_currency_is_converted():
    result = calculate(draft(additional_charges=[extra('2800', 'PKR')], fx=FX_PKR), freight())
    assert result['additional'] == Decimal('10.00') and result['total_seller_cost'] == Decimal('1010.00')
    pkr = calculate(draft(currency='PKR', additional_charges=[extra('10', 'USD')], fx=FX_PKR), freight())
    assert pkr['additional'] == Decimal('2800.00')


def test_additional_charge_in_other_currency_needs_an_exchange_rate():
    with pytest.raises(ValueError, match='exchange rate'):
        calculate(draft(additional_charges=[extra('2800', 'PKR')]), freight())


def test_old_charge_payload_serialises_without_a_currency_key():
    assert 'currency' not in draft(additional_charges=[extra('10')]).model_dump(mode='json')['additional_charges'][0]


def test_freight_quote_charge_in_another_currency_is_rejected():
    with pytest.raises(ValueError, match='freight quote currency'):
        freight(charges=[dict(key='thc', description='THC', category='origin_handling', payer='seller', amount='5', currency='PKR')])


def sales_env(tmp_path, monkeypatch, *, stub_shortlist=True):
    from agents.operations import api as operations
    from agents.buyer_matching import storage
    path = tmp_path / 'trade.db'
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, active INTEGER); INSERT INTO users VALUES(1, 'admin', 1);")
    migration.migrate(path)
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    operations.migrate()
    with storage.connection() as db:
        for agent, payload in (('pricing', '{"minimum_margin": 7}'), ('compliance', '{"quote_authorization": "Allow"}')):
            db.execute("INSERT INTO ops_policy_versions(agent,payload,actor_id,created_at) VALUES(?,?,1,'2025-01-01')", (agent, payload))
    if stub_shortlist:
        monkeypatch.setattr(api, 'valid_shortlist', lambda *_: 1)
    actor = {'id': 1, 'role': 'admin'}
    provider = api.add_provider(api.Provider(
        legal_name='Fixture carrier', website='https://carrier.example', services=['Sea'],
        routes=['Karachi to London'], evidence='Fixture public registry', quotation_method='Manual'), actor)
    api.review('provider', provider['id'], api.Decision(action='approve', reason='Compared source records'), actor)
    return actor, provider, path


@pytest.fixture
def bound_sales(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch, stub_shortlist=False)
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE buyer_match_shortlists(id INTEGER PRIMARY KEY, job_id INTEGER, version INTEGER);
            INSERT INTO buyer_match_shortlists VALUES (1, 1, 1);
        """)
    candidate = {
        'id': 10, 'unit': 'pcs', 'unit_price': '9', 'price_comparable': True,
        'offer': {'catalog_id': 40, 'vendor_id': 50, 'supplier': 'Fixture supplier',
                  'product': 'Corrugated Cartons', 'price': '9', 'currency': 'USD', 'price_unit': 'piece'},
    }
    monkeypatch.setattr(api, 'shortlist_data', lambda *_: {
        'status': 'Approved', 'stale': False, 'delivery_location': '14 Wharf Road, New York, US',
        'payload': {'complete': True, 'unit': 'pcs', 'quantity': '100',
                    'allocations': [{'candidate_id': 10, 'quantity': '100'}]},
    })
    monkeypatch.setattr(api, 'candidates', lambda *_: [candidate])
    shipment = {'destination_country': 'United States', 'destination': 'Port of New York',
                'delivery_location': '14 Wharf Road, New York', 'named_place': '14 Wharf Road, New York, USA',
                'product': 'corrugated  cartons'}
    return actor, provider, path, candidate, shipment


@pytest.mark.parametrize(('shipment_change', 'supplier_change', 'candidate_change', 'message'), [
    ({'named_place': 'Boston, US'}, {}, {}, 'named place'),
    ({'product': 'Kraft Bags'}, {}, {}, 'product'),
    ({}, {'unit_price': '8.99'}, {}, 'price'),
    ({}, {'currency': 'PKR'}, {}, 'currency'),
    ({}, {}, {'unit_price': None, 'price_comparable': False}, 'price'),
])
def test_sales_creation_rejects_values_inconsistent_with_approved_shortlist(
    bound_sales, shipment_change, supplier_change, candidate_change, message,
):
    actor, provider, path, candidate, shipment = bound_sales
    candidate.update(candidate_change)
    quote = api.add_freight(freight(provider_id=provider['id'], shipment=shipment | shipment_change), actor)
    supplier = draft().supplier.model_dump() | supplier_change
    with pytest.raises(api.HTTPException, match=f'(?i){message}') as error:
        api.add_sales(draft(freight_id=quote['id'], supplier=supplier), actor)
    assert error.value.status_code == 409
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM export_records WHERE kind='sales'").fetchone()[0] == 0


def test_sales_approval_rechecks_shortlist_price_for_saved_draft(bound_sales, monkeypatch):
    actor, provider, path, candidate, shipment = bound_sales
    sales = make_sales(actor, provider, {'shipment': shipment})
    assert sales['blockers'] == []

    # Simulate an old draft that saved a price different from the approved shortlist.
    with sqlite3.connect(path) as db:
        saved = json.loads(db.execute('SELECT payload FROM export_records WHERE id=?', (sales['id'],)).fetchone()[0])
        saved['draft']['supplier']['unit_price'] = '8.99'
        db.execute('UPDATE export_records SET payload=? WHERE id=?', (json.dumps(saved), sales['id']))
    decision = api.Decision(action='approve', reason='Compared the original written evidence')
    with pytest.raises(api.HTTPException) as error:
        api.review('sales', sales['id'], decision, actor)
    assert error.value.status_code == 409
    assert any('price' in blocker.lower() for blocker in error.value.detail['blockers'])
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT status FROM export_records WHERE id=?', (sales['id'],)).fetchone()[0] == 'Pending review'

    # A newly reviewed offer and shortlist can carry a different legitimate price.
    updated = candidate | {'unit_price': '8.99', 'offer': candidate['offer'] | {'price': '8.99'}}
    monkeypatch.setattr(api, 'candidates', lambda _db, job_id: [candidate] if job_id == 1 else [updated])
    with sqlite3.connect(path) as db:
        db.execute('INSERT INTO buyer_match_shortlists VALUES (2, 2, 1)')
    replacement = make_sales(actor, provider, {'shipment': shipment, 'source': 'Revised written evidence'},
                             shortlist_id=2, supplier=saved['draft']['supplier'])
    assert api.review('sales', replacement['id'], decision, actor)['status'] == 'Approved'


@pytest.mark.parametrize('country', ['Pakistan', 'India', 'Narnia'])  # D-008/D-038: Gulf and UK are allowed
def test_sales_quote_to_asian_or_unknown_destination_is_blocked(tmp_path, monkeypatch, country):
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    quote = api.add_freight(freight(provider_id=provider['id'], shipment={'destination_country': country}), actor)
    with pytest.raises(api.HTTPException) as error:
        api.add_sales(draft(freight_id=quote['id']), actor)
    assert error.value.status_code == 422 and error.value.detail.startswith('Destination:')


def test_uk_buyer_destination_can_enter_sales_quote_flow(tmp_path, monkeypatch):
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    quote = api.add_freight(freight(provider_id=provider['id'], shipment={'destination_country': 'United Kingdom'}), actor)
    sales = api.add_sales(draft(freight_id=quote['id']), actor)
    assert sales['kind'] == 'sales'


def test_existing_sales_record_with_asian_destination_is_flagged_not_changed(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch)
    good = api.add_freight(freight(provider_id=provider['id']), actor)
    sales = api.add_sales(draft(freight_id=good['id']), actor)
    with sqlite3.connect(path) as db:  # an old record written before the rule existed
        old = json.loads(db.execute('SELECT payload FROM export_records WHERE id=?', (good['id'],)).fetchone()[0])
        old['shipment']['destination_country'] = 'Pakistan'
        db.execute('UPDATE export_records SET payload=? WHERE id=?', (json.dumps(old), good['id']))
        before = db.execute('SELECT status,payload FROM export_records WHERE id=?', (sales['id'],)).fetchone()
    record = api.record('sales', sales['id'], actor)
    assert any(b.startswith('Destination:') for b in record['blockers']) and record['pricing_approved'] is False
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT status,payload FROM export_records WHERE id=?', (sales['id'],)).fetchone() == before


def test_export_audit_record_id_is_indexed(tmp_path):
    path = tmp_path / 'fixture.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE users(id INTEGER)')
    migration.migrate(path)
    migration.migrate(path)  # second run is a no-op and must keep the index
    with sqlite3.connect(path) as db:
        cols = {r[2] for n in [i[1] for i in db.execute('PRAGMA index_list(export_audit)')] for r in db.execute(f'PRAGMA index_info({n})')}
    assert 'record_id' in cols


# --- Review round 2026-12-01: freight vs shipment date, incoterm cost lines, approval traceability ---

DELIVERY = dict(key='door_delivery', description='Final delivery to the buyer', category='delivery', payer='seller', amount='40')


def make_sales(actor, provider, quote_args=None, **draft_args):
    quote_args = dict(quote_args or {})
    quote_args.setdefault('charges', [DELIVERY])  # D-010: the verified quote carries the door-to-door leg
    quote = api.add_freight(freight(provider_id=provider['id'], **quote_args), actor)
    api.review('freight', quote['id'], api.Decision(action='verify', reason='Reviewed original quote'), actor)
    return api.add_sales(draft(freight_id=quote['id'], **draft_args), actor)


def test_freight_expiring_before_shipment_date_blocks_sales(tmp_path, monkeypatch):
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    early = make_sales(actor, provider, {'valid_until': '2099-06-01'})
    assert 'Freight quote expires before shipment date' in early['blockers']
    same = make_sales(actor, provider, {'valid_until': '2099-12-01', 'source': 'Other evidence'})
    assert same['blockers'] == []


@pytest.mark.parametrize('term,category,missing', [
    ('CIF', 'insurance', 'Insurance charge is required for CIF'),
    ('CIP', 'insurance', 'Insurance charge is required for CIP'),
    ('DDP', 'duties_taxes', 'Duties and import tax charge is required for DDP'),
])
def test_incoterm_cost_lines_block_approval_not_creation(tmp_path, monkeypatch, term, category, missing):
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    line = dict(key='cover', description='Cover', category=category, payer='seller', amount='5')
    shipment = {'incoterm': term}
    incomplete = make_sales(actor, provider, {'shipment': shipment})  # creation must still work
    assert missing in incomplete['blockers']
    in_freight = make_sales(actor, provider, {'shipment': shipment, 'charges': [line, DELIVERY], 'source': 'A'})
    assert missing not in in_freight['blockers']
    in_draft = make_sales(actor, provider, {'shipment': shipment, 'source': 'B'}, additional_charges=[line])
    assert missing not in in_draft['blockers']
    with pytest.raises(api.HTTPException) as error:
        api.review('sales', incomplete['id'], api.Decision(action='approve', reason='Compared source records'), actor)
    assert missing in error.value.detail['blockers']


def test_other_incoterms_need_no_insurance_or_duty_line(tmp_path, monkeypatch):
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    assert make_sales(actor, provider, {'shipment': {'incoterm': 'DAP'}})['blockers'] == []


def test_approval_records_policy_version_and_minimum_margin(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch)
    sales = make_sales(actor, provider)
    approved = api.review('sales', sales['id'], api.Decision(action='approve', reason='Compared source records'), actor)
    with sqlite3.connect(path) as db:
        policy_id = db.execute("SELECT id FROM ops_policy_versions WHERE agent='pricing' ORDER BY id DESC").fetchone()[0]
    assert approved['payload']['approval'] == {'pricing_policy_id': policy_id, 'minimum_margin': '7'}
    assert any(f"pricing policy {policy_id}" in e['reason'] and 'minimum margin 7' in e['reason']
               for e in approved['history'])


def test_door_to_door_terms_and_verified_destination_legs(tmp_path, monkeypatch):
    """D-010: approval needs a delivered term and the destination legs from the verified logistics quote."""
    actor, provider, _ = sales_env(tmp_path, monkeypatch)
    cfr = make_sales(actor, provider, {'shipment': {'incoterm': 'CFR'}, 'charges': [], 'source': 'cfr'})
    assert any('Door-to-door delivery is required' in b and 'CFR' in b for b in cfr['blockers'])
    no_leg = make_sales(actor, provider, {'charges': [], 'source': 'no leg'})
    assert 'The verified logistics quote must include final delivery to the buyer' in no_leg['blockers']
    manual = make_sales(actor, provider, {'charges': [], 'source': 'manual'}, additional_charges=[DELIVERY])
    assert any('manual line in the draft is not verified evidence' in b for b in manual['blockers'])
    with pytest.raises(api.HTTPException):
        api.review('sales', manual['id'], api.Decision(action='approve', reason='Compared source records'), actor)
    clearance = dict(DELIVERY, key='clearance', category='import_clearance')
    duties = dict(DELIVERY, key='duties', category='duties_taxes')
    ddp_part = make_sales(actor, provider, {'shipment': {'incoterm': 'DDP'}, 'charges': [DELIVERY, duties], 'source': 'ddp part'})
    assert 'The verified logistics quote must include destination customs clearance' in ddp_part['blockers']
    ddp = make_sales(actor, provider, {'shipment': {'incoterm': 'DDP'}, 'charges': [DELIVERY, duties, clearance], 'source': 'ddp'})
    assert not any('logistics quote' in b or 'Door-to-door' in b for b in ddp['blockers'])



def test_pilot_limits_approval_and_honors_product_floor(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from hashlib import sha256
    from agents.operations import api as operations, product_margins

    database = tmp_path / 'trade.db'
    with sqlite3.connect(database) as db:
        db.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, email TEXT, role TEXT, active INTEGER);
            CREATE TABLE sessions(token TEXT, user_id INTEGER, expires_at TEXT);
            CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE catalog_products(id INTEGER PRIMARY KEY,data TEXT);
            CREATE TABLE buyer_match_shortlists(id INTEGER PRIMARY KEY,job_id INTEGER,payload TEXT);
            INSERT INTO users VALUES
              (1,'Super Admin','admin@example.invalid','admin',1),
              (2,'Manager','manager@example.invalid','supplier_manager',1),
              (3,'Sales','sales@example.invalid','sales',1);
            INSERT INTO catalog_products VALUES(40,'{"name":"Cartons","price":"37.41"}');
            INSERT INTO buyer_match_shortlists VALUES(1,1,'{"allocations":[{"candidate_id":10}]}');
        """)
        for identifier, token in enumerate(('admin-token', 'manager-token', 'sales-token'), 1):
            db.execute("INSERT INTO sessions VALUES(?,?,'2099-01-01')",
                       (sha256(token.encode()).hexdigest(), identifier))
    migration.migrate(database)
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('CARDBOARD_QUOTE_PILOT', '1')
    monkeypatch.setenv('CARDBOARD_PILOT_MINIMUM_MARGIN', '9')
    operations.migrate()
    monkeypatch.setattr(api, 'valid_shortlist', lambda *_: 1)
    monkeypatch.setattr(api, 'candidates', lambda *_: [{'id': 10, 'offer': {'catalog_id': 40}}])
    app = FastAPI()
    app.include_router(api.router)
    app.include_router(product_margins.router)
    client = TestClient(app)
    client.cookies.set('cp_session', 'manager-token')
    product_url = '/api/v1/operations/product-margins'
    assert client.get(product_url).json()['items'] == [{'id': 40, 'name': 'Cartons', 'minimum_margin': None}]
    assert client.post(product_url + '/40', json={'minimum_margin': '10.5'}).status_code == 200
    client.cookies.set('cp_session', 'sales-token')
    assert client.post(product_url + '/40', json={'minimum_margin': '9'}).status_code == 403

    admin = {'id': 1, 'role': 'admin'}
    carrier = api.add_provider(api.Provider(
        legal_name='Fixture carrier', website='https://carrier.example', services=['Sea'], routes=['Karachi to Hamburg'],
        evidence='Fixture public registry', quotation_method='Manual'), admin)
    decision = {'action': 'approve', 'reason': 'Compared the original written evidence'}
    api.review('provider', carrier['id'], api.Decision(**decision), admin)
    freight_id = api.add_freight(freight(provider_id=carrier['id'], charges=[DELIVERY]), admin)['id']
    sales = api.add_sales(draft(freight_id=freight_id), admin)
    other = api.add_sales(draft(11, freight_id=freight_id), admin)
    prefix = '/api/v1/export-quotes'
    source = {'file': ('quote.csv', b'quantity,unit_price\n100,9\n', 'text/csv')}
    sales_url = f"{prefix}/records/sales/{sales['id']}"
    freight_url = f'{prefix}/records/freight/{freight_id}'
    client.cookies.set('cp_session', 'manager-token')
    assert client.get(f'{sales_url}/source').status_code == 403
    assert client.post(f"{prefix}/pilot/{sales['id']}").status_code == 403
    client.cookies.set('cp_session', 'admin-token')

    for url in (freight_url, sales_url):
        assert client.post(f'{url}/source', files=source).status_code == 200
        assert client.get(f'{url}/source').content == source['file'][1]
    assert client.post(f'{freight_url}/review', json={**decision, 'action': 'verify'}).status_code == 200
    assert client.post(f'{sales_url}/review', json=decision).status_code == 409
    designate = f"{prefix}/pilot/{sales['id']}"
    response = client.post(designate)
    assert response.status_code == 409
    assert any('10.5%' in message for message in response.json()['detail']['blockers'])
    assert client.post(product_url + '/40', json={'minimum_margin': '8.5'}).status_code == 200
    assert client.post(designate).status_code == 200
    other_url = f"{prefix}/records/sales/{other['id']}"
    other_designate = f"{prefix}/pilot/{other['id']}"
    assert client.post(f'{other_url}/source', files=source).status_code == 200
    assert client.post(other_designate).status_code == 409
    reject = {**decision, 'action': 'reject'}
    assert client.post(f'{sales_url}/review', json=reject).status_code == 200
    assert client.get(other_url).json()['pilot_can_designate'] is True
    replacement = client.post(other_designate)
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()['pilot_quote_id'] == other['id']
    assert client.get(sales_url).json()['history'][-1]['action'] == 'Pilot superseded'
    assert client.post(f'{sales_url}/review', json=decision).status_code == 409
    approved = client.post(f'{other_url}/review', json=decision)
    assert approved.status_code == 200, approved.text
    assert approved.json()['payload']['approval']['product_minimums'] == {'40': '8.5'}
    assert client.post(f'{other_url}/review', json=reject).status_code == 200
    third = api.add_sales(draft(12, freight_id=freight_id), admin)
    third_url = f"{prefix}/records/sales/{third['id']}"
    assert client.post(f'{third_url}/source', files=source).status_code == 200
    assert client.get(third_url).json()['pilot_can_designate'] is False
    assert client.post(f"{prefix}/pilot/{third['id']}").status_code == 409
