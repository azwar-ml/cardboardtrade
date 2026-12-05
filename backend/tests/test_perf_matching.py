"""S1: matching computes the current inventory once per request, not once per job. Results must not change."""
import json
from collections import Counter

import pytest
from fastapi import HTTPException

from agents.supplier_discovery.storage import connection
from agents.buyer_matching import api, inventory, service
from agents.buyer_matching.storage import digest, settings
from agents.buyer_matching import requirements
from test_buyer_matching import client, seed_offer, create_requirement, run_job  # noqa: F401  (client is a fixture)

ADMIN = {'id': 1, 'role': 'admin'}


def legacy_get_job(c, id, u, *_ignored, **_also_ignored):
    """The pre-optimisation get_job, kept verbatim: it recomputes the inventory for every job."""
    row = c.execute('SELECT * FROM buyer_match_jobs WHERE id=?', (id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Match job not found')
    d = dict(row); r = requirements.get(c, d['requirement_id'], u); d['requirement'] = r; d['snapshot'] = json.loads(d['snapshot'])
    d['policy'] = json.loads(d['policy']); d['result'] = json.loads(d['result']) if d['result'] else None
    current = inventory.offers(c, settings(c))
    d['stale'] = r['stale'] or r['status'] != 'Approved' or inventory.version(current) != d['inventory_version'] or digest(d['policy']) != digest(settings(c).model_dump(mode='json'))
    d['invalidation'] = dict(c.execute('SELECT * FROM buyer_match_invalidations WHERE job_id=?', (id,)).fetchone() or {})
    d['needs_clarification'] = bool(c.execute("SELECT 1 FROM buyer_match_decisions WHERE job_id=? AND action='Needs Clarification' LIMIT 1", (id,)).fetchone())
    d['stale'] = d['stale'] or bool(d['invalidation']) or r['review_version'] != d['snapshot'].get('review_version', 0)
    return d


@pytest.fixture
def world(client, monkeypatch):  # noqa: F811
    """Three suppliers, several jobs (one made stale), a shortlist and a clarification, so every branch is visited."""
    seed_offer(1); seed_offer(2); seed_offer(3, qty=1500)
    first = create_requirement(client); a = run_job(client, first)
    with connection() as conn:  # any inventory change makes every earlier job stale (job a); later jobs stay current
        conn.execute("UPDATE stock_watch SET details=json_set(details,'$.quantity','7') WHERE id=3")
    second = create_requirement(client, quantity='400'); b = run_job(client, second)
    third = create_requirement(client, quantity='900', gsm='300'); c = run_job(client, third)
    r = client.post('/api/v1/buyer-matching/shortlists', json={'job_id': c['id'], 'candidate_ids': [d['id'] for d in c['candidates']][:1], 'reason': 'Perf fixture shortlist'})
    assert r.status_code == 200, r.text
    assert client.post(f"/api/v1/buyer-matching/jobs/{b['id']}/clarification", json={'reason': 'Needs a spec check'}).status_code == 200
    return {'a': a['id'], 'b': b['id'], 'c': c['id']}


def as_legacy(monkeypatch):
    monkeypatch.setattr(service, 'get_job', legacy_get_job)


def count_offer_calls(monkeypatch):
    calls = Counter()
    real = inventory.offers
    def counting(*args, **kwargs):
        calls['n'] += 1
        return real(*args, **kwargs)
    monkeypatch.setattr(inventory, 'offers', counting)
    return calls


def test_get_job_matches_old_code(world):
    with connection() as c:
        for id in world.values():
            assert service.get_job(c, id, ADMIN) == legacy_get_job(c, id, ADMIN)
        assert {True, False} == {legacy_get_job(c, id, ADMIN)['stale'] for id in world.values()}  # both branches covered


def test_lists_and_summary_match_old_code(world, client, monkeypatch):
    def snapshot():
        return {'jobs': client.get('/api/v1/buyer-matching/jobs').json(), 'summary': client.get('/api/v1/buyer-matching/summary').json(),
                'shortlists': client.get('/api/v1/buyer-matching/shortlists').json(), 'job': client.get('/api/v1/buyer-matching/jobs/%d' % world['a']).json()}
    new = snapshot()
    with monkeypatch.context() as m:
        as_legacy(m)
        old = snapshot()
    assert new == old
    assert new['jobs']['total'] == 3 and new['shortlists']['items']


def test_synchronize_invalidates_the_same_jobs(world, monkeypatch):
    with connection() as c:
        expected = sorted(j for j in world.values() if legacy_get_job(c, j, ADMIN)['stale'])
    service.synchronize()
    with connection() as c:
        invalidated = sorted(r[0] for r in c.execute('SELECT job_id FROM buyer_match_invalidations'))
    assert invalidated == expected and expected


def test_inventory_is_computed_once_per_request(world, client, monkeypatch):
    calls = count_offer_calls(monkeypatch)
    for path in ('/jobs', '/summary', '/shortlists'):
        calls['n'] = 0
        assert client.get('/api/v1/buyer-matching' + path).status_code == 200
        assert calls['n'] <= 1, (path, calls['n'])
    calls['n'] = 0
    service.synchronize()
    assert calls['n'] <= 1


def test_shared_inventory_block_reads_inventory_once_and_gives_same_answers(world, monkeypatch):
    calls = count_offer_calls(monkeypatch)
    with connection() as c:
        alone = [service.get_job(c, id, ADMIN) for id in world.values()]
        assert calls['n'] == 3
        calls['n'] = 0
        with service.shared_inventory():
            shared = [service.get_job(c, id, ADMIN) for id in world.values()] + [service.get_job(c, world['a'], ADMIN)]
        assert calls['n'] == 1
        assert shared[:3] == alone
        calls['n'] = 0
        service.get_job(c, world['a'], ADMIN)
        assert calls['n'] == 1  # outside the block nothing is shared


def test_catalog_inventory_reads_review_changes_without_a_stale_batch(client):
    seed_offer()
    with connection() as conn:
        config = settings(conn)
        before = inventory.offers(conn, config)[0]
        assert before['verified']
        conn.execute("""INSERT INTO stock_proposals
            (message_id,watch_id,product_ref,before_data,proposed,evidence,warnings,errors,changes,baseline)
            VALUES(1,1,'follow-up','{}','{}','[]','[]','[]','[]','follow-up')""")
        pending = inventory.offers(conn, config)[0]
        assert pending['freshness']['state'] == 'Under review'
        assert not pending['verified'] and pending['version'] != before['version']
        conn.execute("UPDATE stock_proposals SET status='Rejected' WHERE product_ref='follow-up'")
        restored = inventory.offers(conn, config)[0]
        assert restored['verified'] and restored['version'] == before['version']
