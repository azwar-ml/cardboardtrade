"""S7: qualification prices are filtered and paged in SQL. Results must match the old load-everything code."""
import asyncio
import hashlib
import json

import pytest

from agents.supplier_discovery.storage import connection
from agents.supplier_qualification import api as qapi, workflow
from agents.supplier_qualification.comparison import compare
from agents.supplier_qualification.models import CompareRequest, Evidence
from test_buyer_matching import setup

TYPES = ['carton', '', 'Carton', '  CARTON  ', 'mailer', 'pizza box', 'carton box', 'folding box', 'carton']
BASE = {'packaging_type': 'carton', 'dimensions_mm': '100 x 200 x 300', 'material': 'kraft', 'flute': 'B', 'ply': '3',
        'printing': 'none', 'finishing': 'none'}


def payload(n):
    spec = dict(BASE, packaging_type=TYPES[n % len(TYPES)], material=['kraft', 'white', 'kraft'][n % 3])
    return {'description': 'Price %d' % n, 'specification': spec, 'amount': str(5 + n % 7), 'currency': 'USD' if n % 4 else 'PKR',
            'pieces_per_unit': 1, 'price_unit': 'piece', 'moq': 100, 'tier_min': 1, 'tier_max': None, 'channel': 'wholesale',
            'price_kind': 'advertised', 'delivery_terms': '', 'source_url': 'https://shop%d.example.com/p/%d' % (n % 5, n),
            'source_quote': 'USD %d' % n, 'observed_at': '2025-%02d-10T00:00:00+00:00' % (1 + n % 11), 'evidence_id': 'ev-%d' % n}


@pytest.fixture
def prices_db(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    setup(tmp_path)
    with connection() as c:
        c.execute("INSERT INTO qualification_jobs(lead_id,kind,status,actor,input,fingerprint,created_at) VALUES(NULL,'market','Completed','QA','{}','m1','2025-01-01')")
        job = c.execute('SELECT max(id) FROM qualification_jobs').fetchone()[0]
        for n in range(60):
            s = json.dumps(payload(n))
            c.execute('INSERT INTO qualification_prices(job_id,digest,payload) VALUES(?,?,?)', (job, hashlib.sha256(s.encode()).hexdigest(), s))
    return job


def request(**spec):
    return CompareRequest.model_validate({'specification': dict(BASE, **spec), 'quantity': 500, 'currency': 'USD', 'channel': 'wholesale',
                                          'price_kind': 'advertised', 'exchange_rates': [{'currency': 'PKR', 'target_currency': 'USD', 'rate': '0.0036',
                                          'source_url': 'https://fx.example.com/', 'observed_at': '2025-01-01T00:00:00+00:00'}]})


def legacy_records():
    with connection() as c:
        return [{'id': r['id'], 'reference': json.loads(r['payload'])} for r in c.execute('SELECT * FROM qualification_prices')]


def other_type_free(excluded):
    return [e for e in excluded if 'Different specification packaging_type' not in e['reasons']]


@pytest.mark.parametrize('spec', [{}, {'material': 'white'}, {'packaging_type': 'MAILER'}, {'packaging_type': ' pizza   box '},
                                  {'packaging_type': 'no such type'}, {'packaging_type': ''}])
def test_compare_matches_old_results(prices_db, spec):
    wanted = request(**spec)
    old = compare(wanted, legacy_records())
    new = qapi.market_compare(wanted)
    assert new['matched'] == old['matched']
    assert {k: v for k, v in new.items() if k not in ('excluded',)} == {k: v for k, v in old.items() if k not in ('excluded',)}
    if spec.get('packaging_type') == '':
        assert new['excluded'] == old['excluded']  # nothing can be pre-filtered without a requested type
    else:
        # Only references of a different packaging type are no longer listed as excluded.
        assert new['excluded'] == other_type_free(old['excluded'])


def test_price_list_default_shape_and_paging(prices_db):
    everything = qapi.prices()
    assert [i['id'] for i in everything['items']] == sorted((r['id'] for r in legacy_records()), reverse=True)
    assert set(everything['items'][0]) == {'id', 'job_id', 'reference'}
    assert everything['total'] == 60
    page = qapi.prices(limit=10, offset=5)
    assert page['items'] == everything['items'][5:15]
    assert page['total'] == 60 and page['limit'] == 10 and page['offset'] == 5
    assert qapi.prices(limit=10, offset=55)['items'] == everything['items'][55:]


def test_job_price_step_matches_old_results(prices_db):
    wanted = request()
    evidence = [Evidence(id='e1', url='https://shop1.example.com/p/1/', observed_at='2025-01-01T00:00:00+00:00', kind='supplier', text='plain page')]
    state = {'job': {'id': prices_db, 'input': {'ai': False, 'comparison': wanted.model_dump(mode='json')}, 'lead_id': None},
             'lead': {}, 'evidence': evidence, 'errors': []}
    report = asyncio.run(workflow.evaluate(state))['report']
    old_prices = legacy_records()
    old_refs = [p for p in old_prices if any(s.url.rstrip('/') == p['reference']['source_url'].rstrip('/') for s in evidence)]
    old = compare(wanted, old_prices)
    assert report['market_references'] == old_refs and old_refs  # the fixture really has a matching source
    assert report['comparison']['matched'] == old['matched']
    assert report['comparison']['range'] == old['range'] and report['comparison']['status'] == old['status']
    assert report['comparison']['excluded'] == other_type_free(old['excluded'])


def test_job_price_step_without_comparison_or_prices(prices_db):
    evidence = [Evidence(id='e1', url='https://nowhere.example.com/', observed_at='2025-01-01T00:00:00+00:00', kind='supplier', text='plain page')]
    state = {'job': {'id': prices_db, 'input': {'ai': False}, 'lead_id': None}, 'lead': {}, 'evidence': evidence, 'errors': []}
    report = asyncio.run(workflow.evaluate(state))['report']
    assert report['market_references'] == [] and 'comparison' not in report
    with connection() as c:
        c.execute('DELETE FROM qualification_prices')
    report = asyncio.run(workflow.evaluate(state))['report']
    assert report['comparison'] == {'status': 'Insufficient Comparable Data', 'matched': [], 'excluded': [], 'range': None}
