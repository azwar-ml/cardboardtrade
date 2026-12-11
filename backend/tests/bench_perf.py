"""Manual benchmark for the scalability rows S1, S4, S6 and S7. NOT a unit test: pytest does not collect this file.

It never touches frontend/data/trade.db. It builds a synthetic database in a folder you choose and times
the hot paths on it.

  cd backend
  .venv\\Scripts\\python tests\\bench_perf.py build <folder>            # build the synthetic database once
  .venv\\Scripts\\python tests\\bench_perf.py run <folder> [--runs N]   # time everything (works on a throw-away copy)
  .venv\\Scripts\\python tests\\bench_perf.py run <folder> --only duplicates,prices

Each timing line shows p50 and p95 in milliseconds over N runs and the number of SQL statements
(counted with sqlite3 set_trace_callback) for one run.
"""
import argparse
import asyncio
import datetime as dt
import importlib.util
import json
import os
import shutil
import sqlite3
import statistics
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SIZES = dict(vendors=200, products=5000, leads=500, buyers=300, jobs=300, shortlists=100, prices=2000, watches=2000)


# ---------------------------------------------------------------- measuring
class Counter:
    """Counts SQL statements on every connection opened while it is active."""
    def __init__(self):
        self.count = 0
        self._real = sqlite3.connect

    def __enter__(self):
        counter = self

        def connect(*args, **kwargs):
            conn = counter._real(*args, **kwargs)
            conn.set_trace_callback(lambda s: setattr(counter, 'count', counter.count + 1))
            return conn
        sqlite3.connect = connect
        return self

    def __exit__(self, *exc):
        sqlite3.connect = self._real


def measure(label, fn, runs, results):
    with Counter() as counter:
        fn()  # warm-up run, also the statement count
        statements = counter.count
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    times.sort()
    p50 = statistics.median(times)
    p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))]
    results[label] = {'p50_ms': round(p50, 1), 'p95_ms': round(p95, 1), 'sql': statements, 'runs': runs}
    print(f'{label:<44} p50={p50:>10.1f} ms  p95={p95:>10.1f} ms  sql={statements:>7}', flush=True)


# ---------------------------------------------------------------- building
def load_test_helpers():
    spec = importlib.util.spec_from_file_location('bench_matching_helpers', Path(__file__).with_name('test_buyer_matching.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'trade.db').exists():
        raise SystemExit('Refusing to overwrite an existing database in ' + str(folder))
    os.environ['TRADE_DATA_DIR'] = str(folder)
    helpers = load_test_helpers()
    from agents.supplier_discovery.storage import connection, now
    from agents.buyer_matching import storage, inventory, requirements, normalization
    from agents.buyer_matching.models import Allocation, Plan, Settings
    from agents.operations.api import migrate as operations
    from agents.buyer_discovery import storage as bd
    from agents.supplier_qualification.models import PriceReference
    helpers.setup(folder)
    operations()
    stamp = now()
    work = SIZES
    with connection() as c:
        pass
    # --- vendors, catalog products, stock watches (verified, fresh)
    materials = ['corrugated board', 'kraft', 'duplex board', 'greyboard']
    with connection() as c:
        c.execute('BEGIN')
        for v in range(1, work['vendors'] + 1):
            c.execute("INSERT INTO vendors(id,code,name,status) VALUES(?,?,?,'active')", (v, 'P-%d' % v, 'Perf Supplier %d' % v))
            c.execute("INSERT INTO discovery_leads(id,company,name_key,country,linked_vendor_id,source_type,discovered_at,updated_at) VALUES(?,?,?,'Pakistan',?,'Website Submission',?,?)",
                      (v, 'Perf Supplier %d' % v, 'perfsupplier%d' % v, v, stamp, stamp))
            c.execute("INSERT INTO qualification_jobs(lead_id,kind,status,actor,input,fingerprint,created_at,report,review_status) VALUES(?,'verification','Completed','QA','{}',?,?,?,'Reviewed')",
                      (v, 'identity%d' % v, stamp, json.dumps({'findings': [{'category': 'identity', 'result': 'Supported'}]})))
            c.execute('INSERT INTO stock_policies(vendor_id,enabled,updated_at) VALUES(?,1,?)', (v, stamp))
            job = 'catalog%d' % v
            c.execute("INSERT INTO catalog_jobs(id,vendor_id,fingerprint,name,kind,status,created_by,created_at,updated_at) VALUES(?,?,?,'perf.csv','csv','Published',1,?,?)", (job, v, job, stamp, stamp))
        per_vendor = work['products'] // work['vendors']
        for i in range(1, work['products'] + 1):
            v = (i - 1) // per_vendor + 1
            if v > work['vendors']:
                v = work['vendors']
            job = 'catalog%d' % v
            data = {'name': 'Corrugated cartons %d' % (i % 40), 'line': 'Shipping Box', 'board': materials[i % 4], 'grade': 'A', 'gsm': str(250 + (i % 5) * 25),
                    'length_mm': str(100 + i % 7 * 10), 'width_mm': '200', 'qty': 500 + (i % 9) * 500, 'moq': 100, 'lead_days': 2, 'price': '50', 'currency': 'PKR',
                    'price_unit': 'piece', 'availability': 'Supplier reported stock', 'valid_until': '2099-01-01', 'observed_at': stamp, 'location': 'Lahore'}
            source = {'demo': False, 'content_sha256': 'perf-hash-%d' % i, 'document': 'perf.csv', 'row': i, 'job_id': job, 'row_id': i}
            c.execute("INSERT INTO catalog_rows(id,job_id,ordinal,source,raw,data,identity,status) VALUES(?,?,?,?,'{}',?,?,'Published')",
                      (i, job, i, storage.dump(source), storage.dump(data), 'sku%d' % i))
            c.execute('INSERT INTO catalog_products(id,vendor_id,identity,data,source,row_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                      (i, v, 'sku%d' % i, storage.dump(data), storage.dump(source), i, stamp, stamp))
            c.execute('UPDATE catalog_rows SET published_id=? WHERE id=?', (i, i))
            c.execute("INSERT INTO catalog_audit(job_id,row_id,user_id,action,detail,created_at) VALUES(?,?,1,'Published','{}',?)", (job, i, stamp))
            c.execute("INSERT INTO stock_messages(id,vendor_id,direction,sender,recipient,subject,body,source_id,status,created_at,source_at,simulated) VALUES(?,?,'incoming','s@example.invalid','a@example.invalid','Stock','Confirmed',?,'Processed',?,?,0)",
                      (i, v, 'perf-conf-%d' % i, stamp, stamp))
            extra = {'availability': 'Confirmed', 'quantity': str(data['qty']), 'quantity_unit': 'piece', 'price_confirmed_at': stamp}
            c.execute('INSERT INTO stock_watch(id,vendor_id,catalog_id,last_confirmed_at,source_message_id,base_version,details) VALUES(?,?,?,?,?,?,?)',
                      (i, v, i, stamp, i, storage.dump(data), storage.dump(extra)))
            c.execute("INSERT INTO stock_proposals(id,message_id,watch_id,product_ref,before_data,proposed,evidence,warnings,errors,changes,baseline,status) VALUES(?,?,?,?,'{}','{}','[]','[]','[]','[]','perf','Approved')",
                      (i, i, i, 'SKU%d' % i))
    with connection() as c:
        offers = inventory.offers(c, Settings())
        print('products', len(offers), 'verified', sum(o['verified'] for o in offers))
    # --- buyers (genuine, in target market) and buyer discovery leads
    countries = ['DE', 'FR', 'IT', 'AE', 'US', 'ES', 'NL']
    with connection() as c:
        for n in range(work['buyers']):
            c.execute("INSERT INTO buyers(id,name,country,am_user_id,is_demo,status) VALUES(?,?,?,2,0,'active')",
                      (100 + n, 'Perf Buyer %d Trading GmbH' % n, countries[n % len(countries)]))
    base_words = ['Nordic', 'Atlas', 'Prime', 'Euro', 'Summit', 'Harbor', 'Alpine', 'Delta', 'Orion', 'Vertex']
    with connection() as c:
        for n in range(work['leads']):
            name = '%s %s %d Packaging Imports' % (base_words[n % 10], base_words[(n // 10) % 10], n)
            data = {'company': name, 'website': 'https://www.lead%d.example.com' % n,
                    'country': countries[n % len(countries)], 'city': 'X'}
            bd.save_lead(c, data, 'perf-lead-%d' % n, 'Web', {'q': n})
    # --- qualification prices
    spec_types = ['carton', 'mailer', 'pizza box', 'corrugated sheet', 'folding box']
    with connection() as c:
        for j in range(1, 51):
            c.execute("INSERT INTO qualification_jobs(lead_id,kind,status,actor,input,fingerprint,created_at) VALUES(NULL,'market','Completed','QA','{}',?,?)", ('market%d' % j, stamp))
        market_jobs = [r[0] for r in c.execute("SELECT id FROM qualification_jobs WHERE kind='market'")]
        import hashlib
        for n in range(work['prices']):
            payload = {'description': 'Price %d' % n, 'specification': {'packaging_type': spec_types[n % 5], 'dimensions_mm': '%d x 200 x 100' % (100 + n % 20),
                       'material': 'corrugated', 'flute': 'B', 'ply': '3', 'printing': 'none', 'finishing': 'none'},
                       'amount': '%d.%02d' % (1 + n % 30, n % 100), 'currency': 'USD', 'pieces_per_unit': 1, 'price_unit': 'piece', 'moq': 100 + n % 5,
                       'tier_min': 1, 'tier_max': None, 'channel': 'wholesale', 'price_kind': 'advertised', 'shipping': None, 'tax': None, 'other_cost': None,
                       'delivery_terms': '', 'source_url': 'https://shop%d.example.com/p/%d' % (n % 80, n), 'source_quote': 'USD %d' % n, 'observed_at': '2025-%02d-%02dT00:00:00+00:00' % (1 + n % 11, 1 + n % 27),
                       'evidence_id': 'ev-%d' % n}
            payload = {k: v for k, v in payload.items() if k in PriceReference.model_fields}
            PriceReference.model_validate(payload)  # fail loudly when the synthetic shape drifts from the model
            s = json.dumps(payload)
            c.execute('INSERT INTO qualification_prices(job_id,digest,payload) VALUES(?,?,?)', (market_jobs[n % 50], hashlib.sha256(s.encode()).hexdigest(), s))
    # --- matching requirements, jobs, candidates, shortlists
    admin = {'id': 1, 'role': 'admin'}
    policy = storage.dump(Settings().model_dump(mode='json'))
    with connection() as c:
        version = inventory.version(offers)
        for n in range(work['jobs']):
            buyer = 100 + n % work['buyers']
            r = helpers.req(buyer_id=buyer, product='Corrugated cartons')
            normalized = normalization.normalize(r)
            c.execute("INSERT INTO buyer_match_requirements(buyer_id,source_type,source_id,source_key,source_version,payload,normalized,status,created_by,created_at) VALUES(?,'manual',?,'0','0',?,?,'Approved',1,?)",
                      (buyer, 'perf-%d' % n, r.model_dump_json(), storage.dump(normalized), stamp))
            rid = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            snap = requirements.get(c, rid, admin)
            c.execute("INSERT INTO buyer_match_jobs(requirement_id,fingerprint,snapshot,inventory_version,policy,status,stage,use_ai,actor_id,created_at,result) VALUES(?,?,?,?,?,'Completed','Awaiting human sourcing review',0,1,?,?)",
                      (rid, 'perf-job-%d' % n, storage.dump(snap), version, policy, stamp, storage.dump({'code': 'MATCHES_FOUND'})))
            jid = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            for k in range(4):
                cat = 1 + (n * 4 + k) % work['products']
                c.execute('INSERT INTO buyer_match_candidates(job_id,catalog_id,offer_version,payload) VALUES(?,?,?,?)',
                          (jid, cat, 'v', storage.dump({'offer': {'catalog_id': cat, 'vendor_id': 1, 'supplier': 'Perf Supplier 1'}, 'status': 'Exact Compatible', 'score': str(90 - k)})))
        for n in range(work['shortlists']):
            jid = 1 + n
            cand = c.execute('SELECT id FROM buyer_match_candidates WHERE job_id=? ORDER BY id LIMIT 2', (jid,)).fetchall()
            plan = Plan(
                allocations=[Allocation(candidate_id=row[0], quantity='500') for row in cand],
                complete=True, unit='pcs', quantity='1000', coverage='1',
                explanation='Synthetic benchmark plan',
            )
            c.execute("INSERT INTO buyer_match_shortlists(job_id,payload,status,created_by,created_at,fingerprint) VALUES(?,?,'Approved',1,?,?)",
                      (jid, plan.model_dump_json(), stamp, 'perf-sl-%d' % n))
    # --- export quotes
    from agents.export_quotes import migration
    migration.migrate(folder / 'trade.db')
    from agents.export_quotes import api as eq
    with connection() as c:
        shipment = dict(origin='Karachi', destination_country='DE', destination='Hamburg', delivery_location='Hamburg, Germany', named_place='Hamburg', product='Cartons',
                        quantity=1000, cartons=100, length_cm=100, width_cm=20, height_cm=10, gross_kg=500, shipment_date='2099-12-01', mode='sea_lcl', incoterm='DAP')
        provider = eq.put(c, 'provider', {'legal_name': 'Perf carrier', 'website': 'https://carrier.example/', 'services': ['Sea'], 'routes': ['Karachi to Hamburg'],
                                          'evidence': 'Perf register', 'quotation_method': 'Manual'}, 1)
        c.execute("UPDATE export_records SET status='Approved' WHERE id=?", (provider['id'],))
        freight = eq.put(c, 'freight', {'provider_id': provider['id'], 'shipment': shipment, 'basis': 'weight_measure', 'rate': '50', 'currency': 'USD',
                                        'source_kind': 'provider_quoted', 'source': 'Perf', 'quoted_at': '2025-01-01', 'valid_until': '2099-12-01'}, 1)
        c.execute("UPDATE export_records SET status='Verified' WHERE id=?", (freight['id'],))
        for n in range(100):
            draft = {'shortlist_id': 1 + n, 'freight_id': freight['id'], 'currency': 'USD', 'margin': '10', 'method': 'gross_margin',
                     'supplier': {'supplier': 'Perf Supplier 1', 'source': 'Written', 'currency': 'USD', 'unit_price': '9', 'moq': 100, 'valid_until': '2099-12-01'}}
            eq.put(c, 'sales', {'draft': draft, 'amounts': {'total_seller_cost': '1000', 'selling_price': '1111.12'}, 'shortlist_version': 0}, 1)
        for n in range(100):
            eq.put(c, 'request', {**shipment, 'destination': 'City%d' % n}, 1)
    # --- stock monitoring (S6): a confirmed contact for the first 80 suppliers (80 x 25 = 2,000 watches)
    with connection() as c:
        for v in range(1, 81):
            c.execute("INSERT INTO stock_contacts(vendor_id,name,email,confirmed,do_not_contact,reference,created_at) VALUES(?,?,?,1,0,?,?)",
                      (v, 'Contact %d' % v, 'c%d@example.invalid' % v, 'ref-%d' % v, stamp))
        from agents.supplier_stock_monitor.models import Settings as StockSettings
        c.execute('UPDATE stock_settings SET payload=? WHERE id=1', (StockSettings(automatic_drafts=True).model_dump_json(),))
    print('built', folder)


# ---------------------------------------------------------------- running
def legacy_get_job(c, id, u, *_ignored, **_also_ignored):
    """The matching get_job as it was before S1 was fixed: it re-reads the whole inventory for every job.
    --legacy swaps it in so the old cost can be measured again on the same data."""
    from fastapi import HTTPException
    from agents.buyer_matching import inventory, requirements
    from agents.buyer_matching.storage import digest, settings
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


def run(folder, runs, only, match_jobs=0, legacy=False):
    folder = Path(folder)
    work = folder / '_work'
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    shutil.copy(folder / 'trade.db', work / 'trade.db')  # sync/other writes only ever touch the copy
    if match_jobs:  # keep only the first N match jobs on the throw-away copy (the unoptimised code takes seconds per job)
        db = sqlite3.connect(work / 'trade.db')
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            db.execute('DROP TRIGGER ' + name)
        db.execute('DELETE FROM buyer_match_shortlists WHERE job_id>?', (match_jobs,))
        db.execute('DELETE FROM buyer_match_candidates WHERE job_id>?', (match_jobs,))
        db.execute('DELETE FROM buyer_match_jobs WHERE id>?', (match_jobs,))
        db.commit(); db.close()
    os.environ['TRADE_DATA_DIR'] = str(work)
    from agents.supplier_discovery.storage import connection
    results = {}
    wanted = set(only.split(',')) if only else None

    def want(name):
        return wanted is None or name in wanted
    admin = {'id': 1, 'role': 'admin'}

    if want('matching'):
        from agents.buyer_matching import api as mapi, service
        light = max(1, runs // 3)
        if legacy:
            service.get_job = legacy_get_job
            print('LEGACY get_job in use', flush=True)
        with connection() as c:
            ids = [r[0] for r in c.execute('SELECT id FROM buyer_match_jobs ORDER BY id DESC LIMIT 1')]
            print('match jobs in this run:', c.execute('SELECT count(*) FROM buyer_match_jobs').fetchone()[0],
                  'shortlists:', c.execute('SELECT count(*) FROM buyer_match_shortlists').fetchone()[0], flush=True)
        def one():
            with connection() as c:
                service.get_job(c, ids[0], admin)
        measure('matching.get_job (1 job)', one, runs, results)
        def visible():
            with connection() as c:
                mapi.visible_jobs(c, admin)
        measure('matching.visible_jobs (all jobs)', visible, light, results)
        measure('matching.jobs endpoint', lambda: mapi.jobs(1, admin), light, results)
        measure('matching.summary', lambda: mapi.summary(admin), light, results)
        measure('matching.shortlists (all)', lambda: mapi.shortlists(admin), light, results)
        def sync():
            service.synchronize()
        measure('matching.synchronize (all jobs)', sync, light, results)
    if want('duplicates'):
        from agents.buyer_discovery import storage as bd
        counter = [10000]
        def save():
            counter[0] += 1
            with connection() as c:
                c.execute('BEGIN')
                bd.save_lead(c, {'company': 'Nordic Atlas %d Packaging Imports Ltd' % counter[0], 'website': 'https://www.new%d.example.org' % counter[0]},
                             'bench-%d' % counter[0], 'Web', {})
                c.rollback()
        measure('buyer_discovery.save_lead @500 leads+300 buyers', save, max(runs, 20), results)
        def dup():
            with connection() as c:
                bd.duplicates(c, {'company': 'Nordic Atlas 12 Packaging Imports GmbH', 'website': 'https://www.lead12.example.com'})
        measure('buyer_discovery.duplicates() only', dup, max(runs, 20), results)
    if want('prices'):
        from agents.supplier_qualification import api as qapi, workflow
        from agents.supplier_qualification.models import CompareRequest, Evidence
        measure('qualification.market/prices list', lambda: qapi.prices(), runs, results)
        request = CompareRequest.model_validate({'specification': {'packaging_type': 'carton', 'dimensions_mm': '110 x 200 x 100', 'material': 'corrugated', 'flute': 'B',
                                                                  'ply': '3', 'printing': 'none', 'finishing': 'none'}, 'quantity': 500, 'currency': 'USD',
                                                'channel': 'wholesale', 'price_kind': 'advertised'})
        measure('qualification.market/compare', lambda: qapi.market_compare(request), runs, results)
        evidence = [Evidence(id='e1', url='https://shop3.example.com/p/3', observed_at='2026-01-01', kind='supplier', text='plain page')]
        state = {'job': {'id': 1, 'input': {'ai': False, 'comparison': request.model_dump(mode='json')}, 'lead_id': None}, 'lead': {}, 'evidence': evidence, 'errors': []}
        measure('qualification.job price step (evaluate)', lambda: asyncio.run(workflow.evaluate(state)), runs, results)
    if want('export'):
        from agents.export_quotes import api as eq
        def lst():
            eq.records('sales', admin)
        measure('export_quotes.records/sales (all)', lst, max(1, runs // 3), results)
        measure('export_quotes.records/request (all)', lambda: eq.records('request', admin), runs, results)
    if want('export_shared'):
        from agents.export_quotes import api as eq
        from agents.buyer_matching import service as matching_service
        def shared():
            with matching_service.shared_inventory():
                eq.records('sales', admin)
        measure('export_quotes.records/sales with shared_inventory()', shared, max(3, runs // 3), results)
    if want('stock'):
        os.environ['STOCK_EMAIL_MODE'] = 'mock'
        from agents.supplier_stock_monitor import workflow as sw
        # tick() writes an audit row; the throw-away copy keeps the real data safe.
        measure('stock_monitor.run_cycle (2000 watches)', lambda: sw.run_cycle(None), max(3, runs // 3), results)
    out = folder / ('results-%s.json' % os.environ.get('BENCH_LABEL', 'run'))
    out.write_text(json.dumps(results, indent=2))
    print('saved', out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['build', 'run'])
    parser.add_argument('folder')
    parser.add_argument('--runs', type=int, default=9)
    parser.add_argument('--only', default='')
    parser.add_argument('--legacy', action='store_true', help='time the old per-job inventory read (S1 before)')
    parser.add_argument('--match-jobs', type=int, default=0, help='keep only the first N match jobs (0 = all 300)')
    args = parser.parse_args()
    if args.mode == 'build':
        build(args.folder)
    else:
        run(args.folder, args.runs, args.only, args.match_jobs, args.legacy)
