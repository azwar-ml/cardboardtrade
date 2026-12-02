"""Alternative sourcing: requests, dedupe, blocked research, lead links, status rules, re-run matching. Offline."""
import pytest
from agents.supplier_discovery.storage import connection, now
from test_buyer_matching import client, create_requirement, run_job, seed_offer  # noqa: F401

B = '/api/v1/buyer-matching/sourcing'


def make_gap(client):
    rid = create_requirement(client)
    job = run_job(client, rid)
    assert job['result']['code'] == 'NO_VERIFIED_INVENTORY'
    return rid, job


def test_needs_a_finished_gap(client):
    rid = create_requirement(client)
    r = client.post(B, json={'requirement_id': rid})
    assert r.status_code == 409  # matching has not run yet
    seed_offer(1, qty=5000)
    job = run_job(client, rid)
    assert job['result']['code'] == 'MATCHES_FOUND'
    assert client.post(B, json={'requirement_id': rid}).status_code == 409  # enough stock, no gap


def test_create_snapshot_dedupe_and_audit(client):
    rid, job = make_gap(client)
    gaps = client.get(B + '/gaps').json()['items']
    assert gaps[str(rid)]['gap']['code'] == 'NO_ELIGIBLE_OFFER' and gaps[str(rid)]['request'] is None
    r = client.post(B, json={'requirement_id': rid, 'note': 'Buyer needs this by Q1'})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d['status'] == 'Open' and d['research_state'] == 'Not queued'
    assert d['snapshot']['product'] == 'Corrugated cartons' and d['snapshot']['quantity'] == '1000'
    assert d['snapshot']['delivery_location'] == 'Hamburg, Germany' and d['snapshot']['match_job_id'] == job['id']
    assert d['categories'] == ['Corrugated boxes and cartons']
    again = client.post(B, json={'requirement_id': rid})
    assert again.status_code == 409 and 'already open' in again.json()['detail']
    with connection() as c:
        assert c.execute('SELECT count(*) FROM buyer_sourcing_requests').fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM buyer_audit_log WHERE action='Sourcing request created'").fetchone()[0] == 1
        with pytest.raises(Exception):
            c.execute('UPDATE buyer_sourcing_requests SET snapshot=? WHERE id=1', ('{}',))
        with pytest.raises(Exception):
            c.execute('DELETE FROM buyer_sourcing_events')
    assert client.get(B + '/gaps').json()['items'][str(rid)]['request']['status'] == 'Open'


def test_queue_research_is_blocked_without_provider_and_runs_nothing(client, monkeypatch):
    monkeypatch.delenv('SERPAPI_API_KEY', raising=False)
    rid, _ = make_gap(client)
    d = client.post(B, json={'requirement_id': rid}).json()
    q = client.post(f"{B}/{d['id']}/queue-research", json={'version': d['version']})
    assert q.status_code == 200, q.text
    body = q.json()
    assert body['research_state'] == 'Blocked: search provider not configured'
    assert body['status'] == 'Open'
    assert '/console/admin/agents/supplier-discovery' in body['next_step']['href']
    with connection() as c:
        assert c.execute('SELECT count(*) FROM discovery_jobs').fetchone()[0] == 0  # nothing was started


def test_queue_research_when_ready_still_needs_an_admin_run(client, monkeypatch):
    import agents.buyer_matching.sourcing as S
    monkeypatch.setattr(S, 'provider_state', lambda: {'configured': True, 'automatic_ready': True, 'errors': []})
    rid, _ = make_gap(client)
    d = client.post(B, json={'requirement_id': rid}).json()
    body = client.post(f"{B}/{d['id']}/queue-research", json={'version': d['version']}).json()
    assert body['status'] == 'Research queued' and body['research_state'].startswith('Queued')
    with connection() as c:
        assert c.execute('SELECT count(*) FROM discovery_jobs').fetchone()[0] == 0
    assert 'Nothing runs automatically' in body['next_step']['text']


def test_status_rules_leads_and_rematch(client):
    rid, _ = make_gap(client)
    d = client.post(B, json={'requirement_id': rid}).json()
    v = d['version']
    assert client.post(f"{B}/{d['id']}/status", json={'status': 'Candidates found', 'version': v}).status_code == 409
    with connection() as c:
        c.execute("INSERT INTO discovery_leads(id,company,name_key,country,products,source_type,discovered_at,updated_at) VALUES(77,'QA Board Mill','qaboardmill','Pakistan','[\"Corrugated cartons\"]','Website Submission',?,?)", (now(), now()))
    found = client.get(f"{B}/{d['id']}/leads?q=Board").json()['items']
    assert [x['id'] for x in found] == [77]
    linked = client.post(f"{B}/{d['id']}/candidates", json={'lead_id': 77, 'version': v}).json()
    assert linked['candidate_count'] == 1 and linked['candidates'][0]['lead']['company'] == 'QA Board Mill'
    assert client.post(f"{B}/{d['id']}/candidates", json={'lead_id': 77, 'version': linked['version']}).status_code == 409
    assert client.post(f"{B}/{d['id']}/candidates", json={'lead_id': 9999, 'version': linked['version']}).status_code == 404
    v = linked['version']
    s = client.post(f"{B}/{d['id']}/status", json={'status': 'Candidates found', 'version': v})
    assert s.status_code == 200 and s.json()['status'] == 'Candidates found'
    v = s.json()['version']
    assert client.post(f"{B}/{d['id']}/status", json={'status': 'Offers verified', 'version': v - 1}).status_code == 409
    blocked = client.post(f"{B}/{d['id']}/status", json={'status': 'Offers verified', 'version': v})
    assert blocked.status_code == 409 and 'registered supplier' in blocked.json()['detail']
    assert client.post(f"{B}/{d['id']}/rematch", json={'version': v}).status_code == 409
    # A verified lot from an UNRELATED supplier must not count for this request (security review 2026-12-01).
    seed_offer(1, qty=5000)
    with connection() as c:
        c.execute("INSERT OR IGNORE INTO vendors(id,code,name,status) VALUES(2,'QA-2','QA Board Mill','active')")
        c.execute('UPDATE discovery_leads SET linked_vendor_id=2 WHERE id=77')
    other = client.post(f"{B}/{d['id']}/status", json={'status': 'Offers verified', 'version': v})
    assert other.status_code == 409 and 'verified-inventory' in other.json()['detail']
    # Once the linked supplier itself has verified stock, the request can move on.
    with connection() as c:
        c.execute('UPDATE discovery_leads SET linked_vendor_id=1 WHERE id=77')
    ok = client.post(f"{B}/{d['id']}/status", json={'status': 'Offers verified', 'version': v})
    assert ok.status_code == 200, ok.text
    r = client.post(f"{B}/{d['id']}/rematch", json={'version': ok.json()['version']})
    assert r.status_code == 202, r.text
    job = client.get('/api/v1/buyer-matching/jobs/' + str(r.json()['job']['id'])).json()
    assert job['status'] == 'Completed' and job['result']['code'] == 'MATCHES_FOUND'
    closed = client.post(f"{B}/{d['id']}/status", json={'status': 'Closed', 'version': ok.json()['version'], 'reason': 'Matched after supplier verified'})
    assert closed.status_code == 200 and closed.json()['transitions'] == []
    assert client.post(B, json={'requirement_id': rid}).status_code == 409  # no gap any more


def test_cancel_needs_reason_and_allows_new_request(client):
    rid, _ = make_gap(client)
    d = client.post(B, json={'requirement_id': rid}).json()
    assert client.post(f"{B}/{d['id']}/status", json={'status': 'Cancelled', 'version': d['version'], 'reason': ''}).status_code == 422
    c = client.post(f"{B}/{d['id']}/status", json={'status': 'Cancelled', 'version': d['version'], 'reason': 'Buyer withdrew'})
    assert c.status_code == 200 and c.json()['status'] == 'Cancelled'
    assert client.post(B, json={'requirement_id': rid}).status_code == 201  # one open at a time; a new one is fine


def test_permissions(client):
    rid, _ = make_gap(client)
    d = client.post(B, json={'requirement_id': rid}).json()
    client.cookies.set('cp_session', 'match-owner')  # sales user who owns the buyer: can read, cannot write
    assert client.get(f"{B}/{d['id']}").status_code == 200
    assert client.post(B, json={'requirement_id': rid}).status_code == 403
    assert client.post(f"{B}/{d['id']}/queue-research", json={'version': d['version']}).status_code == 403
    assert client.post(f"{B}/{d['id']}/rematch", json={'version': d['version']}).status_code == 403
    assert client.get(f"{B}/{d['id']}/leads").status_code == 403  # supplier leads are admin-only
    client.cookies.set('cp_session', 'match-other')  # another account's buyer
    assert client.get(f"{B}/{d['id']}").status_code == 403
    assert client.get(B).json()['items'] == []
    client.cookies.clear()
    assert client.get(B).status_code == 401


def test_category_rules():
    import agents.buyer_matching.sourcing as S
    assert S.categories_for({'product': 'Kraft paper bags'}) == ['Kraft paper and paper bags']
    assert S.categories_for({'product': 'Widget'}) == [S.DEFAULT_CATEGORY]
