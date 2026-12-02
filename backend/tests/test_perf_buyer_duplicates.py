"""S4: the buyer duplicate check no longer scans every lead and buyer. It must still find the same duplicates."""
import random

import pytest

from agents.supplier_discovery.storage import connection
from agents.buyer_discovery import storage as bd
from test_buyer_matching import setup

LEADS = [('Nordic Packaging Imports GmbH', 'https://www.nordic-pack.example.com/about'), ('Nordic Pakaging Imports GmbH', 'https://nordic2.example.com'),
         ('Atlas Boxes Ltd', 'https://atlas-boxes.example.org'), ('Atlas Box Ltd.', ''), ('Harbor Trading Company', 'https://harbor.example.net'),
         ('Totally Different Co', 'https://different.example.com'), ('  ', ''), ('A', 'https://a.example.com'), ('Ünïcode Verpackung AG', 'https://uni.example.com')]
BUYERS = [('Nordic Packaging Imports GmbH', 'DE'), ('Atlas Boxes Limited', 'GB'), ('Harbour Trading Co', 'GB'), ('Totally Different Company', 'US'), ('Ünicode Verpackung AG', 'DE')]


def legacy_duplicates(c, data):
    """The pre-optimisation check, kept verbatim: it reads every lead and every buyer."""
    out = []; k = bd.key(data['company']); dom = bd.domain(data.get('website', ''))
    for r in c.execute('SELECT id,company,website FROM buyer_discovery_leads'):
        score = bd.ratio(k, bd.key(r['company'])) if k else 0
        if dom and bd.domain(r['website']) == dom or score >= 92: out.append({'kind': 'lead', 'id': r['id'], 'name': r['company'], 'score': score})
    for r in c.execute('SELECT id,name FROM buyers'):
        score = bd.ratio(k, bd.key(r['name'])) if k else 0
        if score >= 92: out.append({'kind': 'buyer', 'id': r['id'], 'name': r['name'], 'score': score})
    return out


def add_lead(c, company, website):
    stamp = bd.now()
    c.execute("INSERT INTO buyer_discovery_leads(company,name_key,website,domain,discovered_at,updated_at) VALUES(?,?,?,?,?,?)",
              (company, bd.key(company), website, bd.domain(website), stamp, stamp))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv('TRADE_DATA_DIR', str(tmp_path))
    setup(tmp_path)
    with connection() as c:
        for company, website in LEADS:
            add_lead(c, company, website)
        for name, country in BUYERS:
            c.execute("INSERT INTO buyers(name,country,is_demo) VALUES(?,?,0)", (name, country))
    return None


QUERIES = [('Nordic Packaging Imports GmbH', ''), ('Nordic Packaging Imports', ''), ('NORDIC  packaging-imports gmbh.', ''), ('Nordic Pakkaging Imports GmbH', ''),
           ('Nordic Packing Imports GmbH', ''), ('Nordic Packaging Import', 'https://nordic-pack.example.com/contact'), ('Something Else Entirely', 'https://www.nordic-pack.example.com'),
           ('Atlas Boxes', ''), ('Atlas Box Limited', ''), ('Atlas Bxes Ltd', ''), ('Harbor Trading Company', ''), ('Harbour Trading Co', ''), ('Harbor Trading Co Ltd', ''),
           ('Totally Different Company', ''), ('Totally Different', ''), ('Ünicode Verpackung AG', ''), ('Unicode Verpackung AG', ''), ('A', ''), ('B', 'https://a.example.com'),
           ('', 'https://harbor.example.net'), ('   ', ''), ('Zzz', '')]


@pytest.mark.parametrize('company,website', QUERIES)
def test_same_duplicates_as_old_code(db, company, website):
    data = {'company': company, 'website': website}
    with connection() as c:
        assert bd.duplicates(c, data) == legacy_duplicates(c, data)


def test_near_duplicate_names_are_still_found(db):
    with connection() as c:
        found = bd.duplicates(c, {'company': 'Nordic Packaging Imports Gmbh', 'website': ''})
    kinds = {(d['kind'], d['name']) for d in found}
    assert ('lead', 'Nordic Packaging Imports GmbH') in kinds and ('lead', 'Nordic Pakaging Imports GmbH') in kinds and ('buyer', 'Nordic Packaging Imports GmbH') in kinds


def test_random_names_match_old_code_at_scale(db):
    rnd = random.Random(7)
    words = ['nordic', 'atlas', 'prime', 'euro', 'summit', 'harbor', 'alpine', 'delta', 'orion', 'vertex', 'pack', 'box', 'carton', 'import']
    def name():
        return ' '.join(rnd.choice(words) for _ in range(rnd.randint(2, 4))).title() + rnd.choice(['', ' Ltd', ' GmbH', ' Inc.'])
    def typo(text):
        i = rnd.randrange(len(text)); return text[:i] + rnd.choice('xqz') + text[i + 1:] if rnd.random() < .5 else text[:i] + text[i + 1:]
    with connection() as c:
        for n in range(300):
            add_lead(c, name(), 'https://site%d.example.com' % n if n % 3 else '')
        for n in range(150):
            c.execute("INSERT INTO buyers(name,country,is_demo) VALUES(?,?,0)", (name(), 'DE'))
        names = [r[0] for r in c.execute('SELECT company FROM buyer_discovery_leads')] + [r[0] for r in c.execute('SELECT name FROM buyers')]
        for n in range(80):
            company = typo(rnd.choice(names)) if n % 2 else rnd.choice(names)
            data = {'company': company, 'website': 'https://site%d.example.com' % rnd.randrange(300) if n % 5 == 0 else ''}
            assert bd.duplicates(c, data) == legacy_duplicates(c, data), data
