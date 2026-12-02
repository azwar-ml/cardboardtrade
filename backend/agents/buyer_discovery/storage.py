import contextlib, datetime as dt, json, os, re, sqlite3
from pathlib import Path
from urllib.parse import urlsplit
try:
    from rapidfuzz.fuzz import ratio
except ImportError:  # Development environments may install backend requirements later.
    from difflib import SequenceMatcher
    def ratio(a, b): return int(SequenceMatcher(None, a, b).ratio() * 100)
SCHEMA=Path(__file__).with_name('schema.sql')
def database_path():
    from agents.supplier_discovery.storage import database_path as shared_database_path
    return shared_database_path()
def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
@contextlib.contextmanager
def connection():
    c=sqlite3.connect(database_path(),timeout=20); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
    try: yield c; c.commit()
    except BaseException: c.rollback(); raise
    finally: c.close()
def migrate(connection_factory=None):
    with (connection_factory or connection)() as c:
        for s in SCHEMA.read_text(encoding='utf-8').split(';'):
            if s.strip(): c.execute(s)
def key(v): return re.sub('[^a-z0-9]','',(v or '').lower())
def domain(v):
    try: return (urlsplit(v if '://' in v else 'https://'+v).hostname or '').lower().removeprefix('www.')
    except ValueError: return ''
def duplicates(c,data):
    """Leads and buyers that look like the same company: same website domain, or a name at least 92% alike.
    A name that is 92% alike cannot differ much in length, so SQL first drops rows whose length rules them out and
    the fuzzy match only runs on the rest. The answer is the same as comparing every row."""
    out=[]; k=key(data['company']); dom=domain(data.get('website',''))
    lo=int(len(k)*.85) if k else 0; hi=int(len(k)*1.18)+1
    where=[]; params=[]
    if dom: where.append('domain=? OR website LIKE ?'); params+=[dom,'%'+dom+'%']
    if k: where.append('length(name_key) BETWEEN ? AND ?'); params+=[lo,hi]
    if where:
        for r in c.execute('SELECT id,company,website FROM buyer_discovery_leads WHERE '+' OR '.join('('+w+')' for w in where)+' ORDER BY id',params):
            score=ratio(k,key(r['company'])) if k else 0
            if dom and domain(r['website'])==dom or score>=92: out.append({'kind':'lead','id':r['id'],'name':r['company'],'score':score})
    if k:
        # key() drops punctuation, so a buyer name is at least as long as its key: names shorter than lo cannot match.
        for r in c.execute('SELECT id,name FROM buyers WHERE length(name)>=? ORDER BY id',(lo,)):
            score=ratio(k,key(r['name']))
            if score>=92: out.append({'kind':'buyer','id':r['id'],'name':r['name'],'score':score})
    return out
def save_lead(c,data,source_key,source_type,evidence,job_id=None,*,source_url=None,accessed_at=None,actor='buyer-discovery'):
    if c.execute('SELECT 1 FROM buyer_discovery_sources WHERE source_key=?',(source_key,)).fetchone(): return None,True
    dups=duplicates(c,data); stamp=now(); status='Duplicate' if dups else 'Pending Review'
    lead=c.execute('INSERT INTO buyer_discovery_leads(company,name_key,website,domain,country,city,industry,buyer_type,products,relevance,evidence_summary,missing_information,status,duplicate_matches,discovered_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(data['company'],key(data['company']),data.get('website',''),domain(data.get('website','')),data.get('country',''),data.get('city',''),data.get('industry',''),data.get('buyer_type',''),json.dumps(data.get('products',[])),data.get('relevance','Unknown'),json.dumps(evidence),json.dumps(data.get('missing_information',[])),status,json.dumps(dups),stamp,stamp)).lastrowid
    c.execute('INSERT INTO buyer_discovery_sources(lead_id,source_key,source_type,url,job_id,evidence,accessed_at) VALUES(?,?,?,?,?,?,?)',(lead,source_key,source_type,source_url if source_url is not None else data.get('website',''),job_id,json.dumps(evidence),accessed_at or stamp))
    c.execute('INSERT INTO buyer_discovery_activity(lead_id,job_id,actor,action,detail,at) VALUES(?,?,?,?,?,?)',(lead,job_id,actor,'Duplicate detected' if dups else 'Lead created',json.dumps(dups),stamp))
    return lead,bool(dups)
def decoded(r):
    x=dict(r); 
    for f in ('products','evidence_summary','missing_information','duplicate_matches','filters'):
        if f in x:
            try: x[f]=json.loads(x[f])
            except: x[f]=[]
    return x
