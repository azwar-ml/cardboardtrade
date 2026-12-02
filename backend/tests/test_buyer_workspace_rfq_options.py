"""RFQ options show buyer eligibility so the UI can block Asian, unknown and demo buyers before linking."""
from test_buyer_matching import client  # noqa: F401


def test_options_flag_eligibility(client):
    from agents.supplier_discovery.storage import connection
    from agents.buyer_rfq.api import router as rfq_router
    client.app.include_router(rfq_router)
    with connection() as c:
        c.execute("INSERT INTO buyers(id,name,country,is_demo) VALUES(50,'Demo DE','Germany',1)")
    r = client.get('/api/v1/buyer-rfq/options')
    assert r.status_code == 200, r.text
    by_name = {b['name']: b for b in r.json()['buyers']}
    assert by_name['QA Sourcing Buyer']['eligible'] is True
    assert by_name['QA Karachi Buyer']['eligible'] is False and 'target markets' in by_name['QA Karachi Buyer']['reason']
    assert by_name['QA Unknown Buyer']['eligible'] is False
    assert by_name['Demo DE']['eligible'] is False and 'Demo' in by_name['Demo DE']['reason']
