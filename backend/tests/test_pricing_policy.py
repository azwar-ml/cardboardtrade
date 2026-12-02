"""Owner pricing policy (D-009): gross margin, 7-12 %, fixed. Old settings rows are ignored."""
import json
import sqlite3
from decimal import Decimal

import pytest

from agents.export_quotes import api
from agents.operations import legacy
from agents.supplier_discovery.storage import connection, database_fingerprint
from core import profit_policy
from test_export_quotes import draft, freight, sales_env
from test_operations import ROOT, client  # noqa: F401  (client is a pytest fixture)


def set_policy(path, **values):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)')
        db.execute("DELETE FROM settings WHERE key LIKE 'profit_%'")
        db.executemany('INSERT INTO settings VALUES(?,?)', [(k, str(v)) for k, v in values.items()])


FIXED = ('gross_margin', '7', '12')


def test_policy_is_fixed_whatever_the_settings_say(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch)
    with connection() as db:
        state = profit_policy.read(db)
    assert (state['method'], state['band_min'], state['band_max']) == FIXED
    assert state['pending'] is False and state['decided'] == 'D-009' and state['settings_conflict'] is False
    assert state['method_in_use'] == 'gross_margin' and state['band_in_use'] == (Decimal(7), Decimal(12))
    set_policy(path, profit_method='markup', profit_band_min='5', profit_band_max='15')  # old rows are ignored
    with connection() as db:
        state = profit_policy.read(db)
    assert (state['method'], state['band_min'], state['band_max']) == FIXED
    assert state['pending'] is False and state['settings_conflict'] is True
    set_policy(path, profit_method='gross_margin', profit_band_min='7', profit_band_max='12')  # same as the fixed policy
    with connection() as db:
        assert profit_policy.read(db)['settings_conflict'] is False
    set_policy(path, profit_method='markup', profit_band_min='12', profit_band_max='7')  # broken band
    with connection() as db:
        state = profit_policy.read(db)
    assert state['band_min'] == '7' and state['pending'] is False and state['settings_conflict'] is True
    assert profit_policy.read(sqlite3.connect(':memory:'))['pending'] is False  # no settings table at all


def test_quotes_always_use_gross_margin_inside_the_fixed_band(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch)
    set_policy(path, profit_method='markup', profit_band_min='5', profit_band_max='15')  # must not change anything
    quote = api.add_freight(freight(provider_id=provider['id']), actor)
    sales = api.add_sales(draft(10, freight_id=quote['id']), actor)
    assert sales['payload']['draft']['method'] == 'gross_margin'
    assert sales['payload']['amounts']['selling_price'] == '1111.12'  # cost / (1 - 10%)
    for margin in (6.99, 12.01, 14):
        with pytest.raises(api.HTTPException) as error:
            api.add_sales(draft(margin, freight_id=quote['id']), actor)
        assert error.value.status_code == 422 and 'between 7 and 12' in error.value.detail
    with pytest.raises(api.HTTPException) as error:
        api.add_sales(draft(10, freight_id=quote['id'], method='markup'), actor)
    assert error.value.status_code == 422
    summary = api.summary()['profit_policy']
    assert summary['pending'] is False and summary['method'] == 'gross_margin'


def test_old_settings_rows_do_not_block_an_existing_quote(tmp_path, monkeypatch):
    actor, provider, path = sales_env(tmp_path, monkeypatch)
    quote = api.add_freight(freight(provider_id=provider['id']), actor)
    sales = api.add_sales(draft(10, freight_id=quote['id']), actor)
    assert sales['payload']['amounts']['selling_price'] == '1111.12'
    set_policy(path, profit_method='markup', profit_band_min='11', profit_band_max='15')  # old owner rules, now ignored
    record = api.record('sales', sales['id'], actor)
    assert not any('outside the allowed band' in b for b in record['blockers'])
    assert not any('differs from the owner' in b for b in record['blockers'])
    assert api.summary()['profit_policy']['settings_conflict'] is True


@pytest.mark.parametrize('ops_minimum,expected,warns', [
    (None, 7, False), ('', 7, False), ('9', 9, False), ('7', 7, False), ('12', 12, False),
    ('12.1', 7, True), ('5', 7, True),
])
def test_effective_minimum_never_leaves_the_owner_band(ops_minimum, expected, warns):
    minimum, warning = profit_policy.effective_minimum(ops_minimum)
    assert minimum == Decimal(expected) and bool(warning) is warns


def test_legacy_endpoint_sets_and_clears_policy_and_guards_margin(client):  # noqa: F811
    client.cookies.set('cp_session', 'match-admin')
    bound = {'X-Expected-Trade-Database': database_fingerprint()}
    with connection() as conn:
        conn.execute("INSERT OR REPLACE INTO settings VALUES('margin_pct','10')")
    url = ROOT + '/legacy/profit-policy'
    empty = legacy.version([])
    only_one = client.post(url, json={'version': empty, 'profit_band_min': 7}, headers=bound)
    assert only_one.status_code == 422  # both ends of the band, or neither
    reversed_band = client.post(url, json={'version': empty, 'profit_band_min': 12, 'profit_band_max': 7}, headers=bound)
    assert reversed_band.status_code == 422
    saved = client.post(url, json={'version': empty, 'profit_method': 'markup', 'profit_band_min': 8, 'profit_band_max': 11}, headers=bound)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {'changed': True, 'margin_outside_band': False}
    with connection() as conn:
        state = profit_policy.read(conn)
        rows = [list(r) for r in conn.execute(profit_policy.QUERY)]
    assert rows == [['profit_band_max', '11.0'], ['profit_band_min', '8.0'], ['profit_method', 'markup']]  # kept on file
    assert state['method'] == 'gross_margin' and state['band_min'] == '7' and state['pending'] is False  # but ignored
    assert state['settings_conflict'] is True
    stale = client.post(url, json={'version': empty, 'profit_method': 'gross_margin'}, headers=bound)
    assert stale.status_code == 409
    # The margin saved through the old pricing endpoint must sit inside the fixed 7-12 band.
    with connection() as conn:
        before = [list(r) for r in conn.execute(legacy.PRICING_QUERY)]
    body = {'version': legacy.version(before), 'fx_pkr_per_usd': 280, 'margin_pct': 13, 'fob_usd_per_cbm': 9, 'min_margin_usd_per_pc': 0.005}
    outside = client.post(ROOT + '/legacy/pricing', json=body, headers=bound)
    assert outside.status_code == 422 and 'owner pricing band' in outside.json()['detail']
    inside = client.post(ROOT + '/legacy/pricing', json={**body, 'margin_pct': 10}, headers=bound)
    assert inside.status_code == 200, inside.text
    cleared = client.post(url, json={'version': legacy.version(rows)}, headers=bound)
    assert cleared.status_code == 200 and cleared.json()['changed'] is True
    with connection() as conn:
        assert profit_policy.read(conn)['settings_conflict'] is False
        assert conn.execute("SELECT count(*) FROM settings WHERE key LIKE 'profit_%'").fetchone()[0] == 0
