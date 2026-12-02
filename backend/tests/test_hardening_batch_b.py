"""Regression tests for the 2026-11-29 hardening batch, part B (portal, diagnostics, duplicate matching, catalog, queue, indexes)."""
import asyncio
import json
import sqlite3

from test_discovery import database  # noqa: F401  (fixture)
from test_stock_monitor import stock  # noqa: F401  (fixture)
from agents.supplier_stock_monitor import storage
from agents.supplier_discovery import storage as discovery_storage


# ---------- 4. portal monitor update keeps the supplier's confirmation unless a key field changes ----------

def _stage(monkeypatch, fields, data):
    from agents.supplier_discovery import portal
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.executescript("""CREATE TABLE fake(id INTEGER, kind TEXT, vendor_id INTEGER, parent_id INTEGER, natural_key TEXT, payload TEXT);
        CREATE TABLE supplier_catalog_stock_links(catalog_id INTEGER, stock_id INTEGER);
        INSERT INTO fake VALUES(1,'stock',1,NULL,'lot','{"quantity": 50, "confirmed": "2026-11-01", "price": "2"}');
        INSERT INTO supplier_catalog_stock_links VALUES(1,1);""")
    monkeypatch.setattr(portal, 'RECORDS', 'SELECT r.id,r.kind,r.vendor_id,r.parent_id,r.natural_key,r.payload FROM fake r')
    saved = {}
    monkeypatch.setattr(portal, 'store', lambda conn, vendor, kind, key, parent, payload, actor: saved.update(payload))
    message = {'id': 5, 'vendor_id': 1, 'simulated': 0, 'direction': 'incoming', 'created_at': '2026-11-29T00:00:00Z'}
    portal.stage_monitor_update(conn, 1, message, 9, fields, data, 1)
    return saved


def test_monitor_update_keeps_confirmed_when_only_other_fields_change(monkeypatch):
    saved = _stage(monkeypatch, ['valid_until'], {'valid_until': '2026-12-31'})
    assert saved['confirmed'] == '2026-11-01' and saved['valid_until'] == '2026-12-31'


def test_monitor_update_clears_confirmed_when_price_changes(monkeypatch):
    saved = _stage(monkeypatch, ['price'], {'price': '3'})
    assert 'confirmed' not in saved


# ---------- 5. diagnostics tolerate bad activity rows ----------

def test_public_sources_skips_bad_rows():
    from agents.supplier_discovery import diagnostics
    rows = [{'action': 'Public supplier evidence recorded', 'detail': detail}
            for detail in ('not json', '{"no":"url"}', '{"url":"https://a.invalid/"}', '[1,2]', '')]
    rows.append({'action': 'Other', 'detail': '{"url":"https://skip.invalid/"}'})
    assert diagnostics.public_sources(rows) == ['https://a.invalid/']


# ---------- 8. duplicate matching ----------

def test_empty_name_key_never_matches_and_real_matches_still_found(database):
    with discovery_storage.connection() as c:
        first, _ = discovery_storage.save_lead(c, {'company': 'شرکت الف', 'website': '', 'products': []}, 'urdu-1', 'Automated Discovery', {}, '')
        second, _ = discovery_storage.save_lead(c, {'company': 'کمپنی ب', 'website': '', 'products': []}, 'urdu-2', 'Automated Discovery', {}, '')
        assert first != second
        assert discovery_storage.matches(c, {'company': 'کمپنی ب'}) == []
        lead, _ = discovery_storage.save_lead(c, {'company': 'Acme Cartons Ltd', 'website': 'https://www.acme.invalid/', 'email': 'Sales@Acme.invalid', 'products': []}, 'acme-1', 'Automated Discovery', {}, '')
        by_name = discovery_storage.matches(c, {'company': 'ACME cartons, ltd'})
        assert [m['id'] for m in by_name if m['kind'] == 'lead'] == [lead] and by_name[0]['reasons'] == ['company name']
        by_domain = discovery_storage.matches(c, {'company': 'Other Name', 'domain': 'acme.invalid'})
        assert by_domain[0]['reasons'] == ['website domain']
        by_email = discovery_storage.matches(c, {'company': 'Other Name', 'email': ' sales@acme.invalid '})
        assert by_email[0]['reasons'] == ['business email']
        plan = ' | '.join(r[3] for r in c.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM discovery_leads WHERE name_key=? OR domain=? OR lower(trim(email))=?", ('a', 'b', 'c')))
        assert 'SCAN discovery_leads' not in plan, plan


# ---------- 9. catalog duplicates use preloaded products ----------

def test_catalog_duplicates_with_preloaded_products_matches_default(stock):
    from agents.supplier_catalog_intake import workflow as catalog_workflow
    with storage.connection() as c:
        row = c.execute('SELECT data,identity FROM catalog_products WHERE id=1').fetchone()
        data = json.loads(row['data'])
        plain = catalog_workflow.duplicates(c, 1, data, row['identity'])
        preloaded = catalog_workflow.duplicates(c, 1, data, row['identity'], products=catalog_workflow.vendor_products(c, 1))
        assert plain == preloaded and plain[0]
        products = catalog_workflow.vendor_products(c, 1)
        queries = []
        c.set_trace_callback(queries.append)
        for _ in range(5):
            catalog_workflow.duplicates(c, 1, data, row['identity'], products=products)
        assert not [q for q in queries if 'FROM catalog_products' in q]


# ---------- 10. queue tick no longer starves new leads ----------

def test_queue_tick_selects_leads_that_need_work(database):
    from agents.supplier_qualification import workflow as qualification_workflow, storage as qstorage
    qstorage.migrate()
    with discovery_storage.connection() as c:
        c.execute('UPDATE qualification_settings SET auto_enabled=1,batch_size=1')
        stamp = discovery_storage.now()
        for i in range(1, 502):
            c.execute("INSERT INTO discovery_leads(id,company,name_key,source_type,discovered_at,updated_at) VALUES(?,?,?,'Website Submission',?,?)",
                      (i, f'Lead {i}', f'lead{i}', stamp, stamp))
            if i <= 500:
                c.execute("INSERT INTO qualification_jobs(lead_id,kind,status,actor,input,fingerprint,created_at) VALUES(?,'verification','Completed','t','{}',?,?)",
                          (i, f'fp{i}', '2099-01-01T00:00:00Z'))
    asyncio.run(qualification_workflow.queue_tick())
    with discovery_storage.connection() as c:
        assert c.execute("SELECT count(*) FROM qualification_jobs WHERE lead_id=501").fetchone()[0] == 1


# ---------- 11. indexes ----------

def test_expected_indexes_exist(stock):
    wanted = {
        'catalog_jobs': ['status'], 'stock_jobs': ['status'], 'stock_requests': ['status', 'next_followup_at'],
        'stock_messages': ['vendor_id', 'direction', 'sent_at'], 'discovery_sources': ['lead_id'],
        'discovery_attempts': ['job_id'], 'discovery_activity': ['lead_id'], 'qualification_jobs': ['lead_id', 'status'],
        'stock_audit': ['action', 'id'],
    }
    with storage.connection() as c:
        for table, columns in wanted.items():
            found = [[r[2] for r in c.execute(f'PRAGMA index_info({i[1]})')] for i in c.execute(f'PRAGMA index_list({table})')]
            assert columns in found, (table, columns, found)
        activity = [[r[2] for r in c.execute(f'PRAGMA index_info({i[1]})')] for i in c.execute('PRAGMA index_list(discovery_activity)')]
        assert ['job_id'] in activity
