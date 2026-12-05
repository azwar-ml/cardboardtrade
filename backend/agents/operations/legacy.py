"""Authoritative transactions for protected legacy console actions."""
import hashlib
import json
import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field, SecretStr, model_validator

from agents.buyer_discovery.geography import countries, normalized
from agents.supplier_discovery.api import admin
from agents.supplier_discovery.storage import connection, database_fingerprint, key, now
from core import profit_policy
from core.roles import ConsoleRole
from .api import enforce_action
from .pricing import StrictModel

VENDOR_FIELDS = ('name','legal_name','city','address','website','email','status','am_user_id','notes')
PRICING_KEYS = ('fx_pkr_per_usd','margin_pct','fob_usd_per_cbm','min_margin_usd_per_pc')
PRICING_QUERY = """SELECT key,value FROM settings WHERE key IN
    ('fx_pkr_per_usd','margin_pct','fob_usd_per_cbm','min_margin_usd_per_pc') ORDER BY key"""
LANE_QUERY = 'SELECT code,CAST(rate_40hc_usd AS TEXT) rate,transit_days,active FROM freight_lanes ORDER BY code'
ORIGIN_QUERY = 'SELECT city,CAST(inland_usd_per_cbm AS TEXT) rate FROM origins ORDER BY city'
router = APIRouter(prefix='/api/v1/operations', dependencies=[Depends(admin)])


class UserCreate(StrictModel):
    name: str = Field(min_length=1,max_length=200)
    email: str = Field(max_length=254,pattern=r'^\S+@\S+\.\S+$')
    initials: str = Field(min_length=1,max_length=3)
    role: ConsoleRole
    password: SecretStr = Field(min_length=8,max_length=512)


class UserChange(StrictModel):
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    role: ConsoleRole
    active: bool
    password: Optional[SecretStr] = Field(None,min_length=8,max_length=512)


def version(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def confirm_database(x_expected_trade_database: str = Header()) -> None:
    if x_expected_trade_database != database_fingerprint():
        raise HTTPException(409, 'Console and backend database identity differ')


class VendorChange(StrictModel):
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    name: str = Field(min_length=1, max_length=300)
    legal_name: Optional[str] = Field(None,max_length=300)
    city: Optional[str] = Field(None,max_length=200)
    address: Optional[str] = Field(None,max_length=1000)
    website: Optional[str] = Field(None,max_length=1000)
    email: Optional[str] = Field(None,max_length=254,pattern=r'^\S+@\S+\.\S+$')
    status: Literal['prospect','onboarding','active','blocked']
    am_user_id: Optional[int] = Field(None,gt=0)
    notes: Optional[str] = Field(None,max_length=5000)


class PricingChange(StrictModel):
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    fx_pkr_per_usd: float = Field(gt=0,allow_inf_nan=False)
    margin_pct: float = Field(ge=0,allow_inf_nan=False)
    fob_usd_per_cbm: float = Field(ge=0,allow_inf_nan=False)
    min_margin_usd_per_pc: float = Field(ge=0,allow_inf_nan=False)


class ProfitPolicyChange(StrictModel):
    """The owner's pricing method and band (OQ-047). Leave a field empty to keep it unset."""
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    profit_method: Optional[Literal['gross_margin','markup']] = None
    profit_band_min: Optional[float] = Field(None,ge=0,lt=100,allow_inf_nan=False)
    profit_band_max: Optional[float] = Field(None,gt=0,lt=100,allow_inf_nan=False)

    @model_validator(mode='after')
    def band_pair(self):
        low, high = self.profit_band_min, self.profit_band_max
        if (low is None) != (high is None):
            raise ValueError('Set both ends of the band, or neither')
        if low is not None and low >= high:
            raise ValueError('The band minimum must be below the maximum')
        return self


class Lane(StrictModel):
    code: str = Field(min_length=1,max_length=80)
    rate: float = Field(ge=0,allow_inf_nan=False)
    transit_days: int = Field(ge=0,le=3650)
    active: bool


class Origin(StrictModel):
    city: str = Field(min_length=1,max_length=200)
    rate: float = Field(ge=0,allow_inf_nan=False)


class FreightChange(StrictModel):
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    lanes: list[Lane] = Field(max_length=1000)
    origins: list[Origin] = Field(max_length=1000)


def check_version(expected, actual):
    if expected != version(actual):
        raise HTTPException(409, 'Record changed. Refresh before saving.')


def record(conn, user, kind, resource, before, after):
    conn.execute('INSERT INTO discovery_activity(actor,action,detail,at) VALUES(?,?,?,?)',
                 (user['email'],kind,json.dumps({'resource':resource,'previous_version':version(before),
                                                'new_version':version(after)}),now()))


def password_hash(password):
    salt = secrets.token_hex(16)
    encoded = hashlib.scrypt(password.get_secret_value().encode(),salt=salt.encode(),n=16384,r=8,p=1,dklen=32)
    return salt+':'+encoded.hex()


@router.post('/legacy/users', dependencies=[Depends(confirm_database)])
def create_user(change: UserCreate, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        email = change.email.lower()
        if conn.execute('SELECT 1 FROM users WHERE lower(email)=?',(email,)).fetchone():
            raise HTTPException(409,'That account already exists')
        proposed = [change.name,email,change.initials,change.role]
        enforce_action(conn,'agent_configuration','create-user',user['id'],version(proposed))
        identity = conn.execute('INSERT INTO users(name,email,initials,role,password_hash) VALUES(?,?,?,?,?)',
                                (*proposed,password_hash(change.password))).lastrowid
        record(conn,user,'Console account created',identity,[],[change.role,1])
        return {'changed':True}


@router.post('/legacy/users/{identity}', dependencies=[Depends(confirm_database)])
def update_user(identity: int, change: UserChange, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT role,active,password_hash FROM users WHERE id=?',(identity,)).fetchone()
        if not row:
            raise HTTPException(404,'Console account does not exist')
        if identity == user['id'] and (change.role != 'admin' or not change.active):
            raise HTTPException(409,'The current administrator account must remain active')
        visible = [row['role'],row['active']]
        after = [change.role,int(change.active)]
        if visible == after and change.password is None:
            return {'changed':False}
        check_version(change.version,list(row))
        enforce_action(conn,'agent_configuration',f'user:{identity}',user['id'],
                       [change.version,after,change.password is not None])
        if change.password is None:
            conn.execute('UPDATE users SET role=?,active=? WHERE id=?',(*after,identity))
        else:
            conn.execute('UPDATE users SET role=?,active=?,password_hash=? WHERE id=?',
                         (*after,password_hash(change.password),identity))
        conn.execute('DELETE FROM sessions WHERE user_id=?',(identity,))
        record(conn,user,'Console account updated',identity,visible,after)
        return {'changed':True}


def portal_qualified(conn, identity, submitted):
    """D-006: an admin-approved portal company + document review is identity evidence for activation too."""
    from agents.supplier_stock_monitor.domain import portal_identity
    ok, company = portal_identity(conn, identity)
    names = {key(submitted.name), key(submitted.legal_name)}
    return ok and bool(company) and key(company.get('title') or company.get('legal_name') or '') in names


def qualified(conn, identity, submitted):
    if portal_qualified(conn, identity, submitted):
        return True
    row = conn.execute("""SELECT j.report,j.review_status,j.status,l.company,l.status lead_status FROM qualification_jobs j
        JOIN discovery_leads l ON l.id=j.lead_id WHERE l.linked_vendor_id=? AND j.kind='verification'
        ORDER BY j.id DESC LIMIT 1""", (identity,)).fetchone()
    return (row and row['status']=='Completed' and row['review_status']=='Reviewed' and row['lead_status']=='Reviewed'
            and key(row['company']) in {key(submitted.name),key(submitted.legal_name)}
            and any(f.get('category')=='identity' and f.get('result')=='Supported'
                    for f in json.loads(row['report'] or '{}').get('findings',[])))


@router.post('/legacy/vendors/{identity}', dependencies=[Depends(confirm_database)])
def update_vendor(identity: int, change: VendorChange, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM vendors WHERE id=?', (identity,)).fetchone()
        if not row:
            raise HTTPException(404, 'Supplier does not exist')
        before = [row[field] for field in VENDOR_FIELDS]
        after = [getattr(change, field) for field in VENDOR_FIELDS]
        if before == after:
            return {'changed':False}
        check_version(change.version, before)
        if change.am_user_id and not conn.execute('SELECT 1 FROM users WHERE id=? AND active=1', (change.am_user_id,)).fetchone():
            raise HTTPException(422, 'Select an active account manager')
        changes_identity = (row['name'],row['legal_name']) != (change.name,change.legal_name)
        if change.status == 'active' and (row['status'] != 'active' or changes_identity) and not qualified(conn,identity,change):
            raise HTTPException(409, 'Activation requires an Admin-reviewed independent identity evaluation for this supplier')
        enforce_action(conn,'supplier_qualification',f'vendor:{identity}',user['id'],[change.version,version(after)])
        conn.execute('UPDATE vendors SET '+','.join(field+'=?' for field in VENDOR_FIELDS)+' WHERE id=?', (*after,identity))
        if change.status == 'blocked':
            conn.execute("UPDATE items SET status='offline' WHERE vendor_id=? AND status='online'", (identity,))
        record(conn,user,'Supplier profile updated',identity,before,after)
        return {'changed':True}


@router.post('/legacy/pricing', dependencies=[Depends(confirm_database)])
def update_pricing(change: PricingChange, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        before = [list(row) for row in conn.execute(PRICING_QUERY)]
        after = [[field,str(getattr(change,field))] for field in sorted(PRICING_KEYS)]
        if len(before) == len(after) and all(float(old[1]) == float(new[1]) for old,new in zip(before,after)):
            return {'changed':False}
        check_version(change.version,before)
        # Once the owner has set a band, the saved margin must sit inside it (both apps share one rule).
        state = profit_policy.read(conn)
        if state['band_min'] is not None and not (float(state['band_min']) <= change.margin_pct <= float(state['band_max'])):
            raise HTTPException(422, f"Margin must be between {state['band_min']} and {state['band_max']} percent (owner pricing band)")
        enforce_action(conn,'agent_configuration','legacy-pricing',user['id'],[change.version,version(after)])
        conn.executemany('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',after)
        record(conn,user,'Legacy pricing updated','pricing',before,after)
        return {'changed':True}


@router.post('/legacy/profit-policy', dependencies=[Depends(confirm_database)])
def update_profit_policy(change: ProfitPolicyChange, user=Depends(admin)):
    """Set or clear the owner's pricing method and band. Empty values delete the setting, so it counts as unset."""
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        before = [list(row) for row in conn.execute(profit_policy.QUERY)]
        wanted = {'profit_method':change.profit_method,
                  'profit_band_min':None if change.profit_band_min is None else str(change.profit_band_min),
                  'profit_band_max':None if change.profit_band_max is None else str(change.profit_band_max)}
        after = [[key,value] for key,value in sorted(wanted.items()) if value is not None]
        if before == after:
            return {'changed':False}
        check_version(change.version,before)
        margin = conn.execute("SELECT value FROM settings WHERE key='margin_pct'").fetchone()
        enforce_action(conn,'agent_configuration','legacy-profit-policy',user['id'],[change.version,version(after)])
        for key,value in wanted.items():
            if value is None:
                conn.execute('DELETE FROM settings WHERE key=?',(key,))
            else:
                conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
        record(conn,user,'Pricing policy updated','profit-policy',before,after)
        outside = (margin is not None and change.profit_band_min is not None
                   and not (change.profit_band_min <= float(margin[0]) <= change.profit_band_max))
        return {'changed':True,'margin_outside_band':outside}


@router.post('/legacy/freight', dependencies=[Depends(confirm_database)])
def update_freight(change: FreightChange, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        lanes, origins = ([list(row) for row in conn.execute(query)] for query in (LANE_QUERY,ORIGIN_QUERY))
        if sorted(row.code for row in change.lanes) != [row[0] for row in lanes] or sorted(row.city for row in change.origins) != [row[0] for row in origins]:
            raise HTTPException(409, 'Freight configuration changed. Refresh before saving.')
        before = [lanes,origins]
        desired = change.model_dump(exclude={'version'})
        if (all((float(current[1]),current[2],bool(current[3])) == (row.rate,row.transit_days,row.active)
                for row,current in zip(sorted(change.lanes,key=lambda lane:lane.code),lanes))
            and all(float(current[1]) == row.rate for row,current in zip(sorted(change.origins,key=lambda origin:origin.city),origins))):
            return {'changed':False}
        check_version(change.version,before)
        enforce_action(conn,'agent_configuration','legacy-freight',user['id'],[change.version,version(desired)])
        conn.executemany('UPDATE freight_lanes SET rate_40hc_usd=?,transit_days=?,active=? WHERE code=?',
                         [(row.rate,row.transit_days,row.active,row.code) for row in change.lanes])
        conn.executemany('UPDATE origins SET inland_usd_per_cbm=? WHERE city=?',[(row.rate,row.city) for row in change.origins])
        after = [[list(row) for row in conn.execute(query)] for query in (LANE_QUERY,ORIGIN_QUERY)]
        record(conn,user,'Legacy freight updated','freight',before,after)
        return {'changed':True}


BUYER_FIELDS = ('name','country','city','industry','port_code','interests','choice_pref','min_order_pcs',
                'incoterm','status','blocked_reason','am_user_id','notes')


class BuyerChange(StrictModel):
    version: str = Field(pattern=r'^[a-f0-9]{64}$')
    name: str = Field(min_length=1,max_length=300)
    country: str = Field(min_length=1,max_length=200)
    city: Optional[str] = Field(None,max_length=200)
    industry: Optional[str] = Field(None,max_length=200)
    port_code: Optional[str] = Field(None,max_length=80)
    interests: list[str] = Field(max_length=100)
    choice_pref: Literal['mixed','1st','2nd']
    min_order_pcs: Optional[int] = Field(None,ge=0)
    incoterm: Literal['CFR','FOB']
    status: Literal['active','prospect','blocked']
    blocked_reason: Optional[str] = Field(None,max_length=1000)
    am_user_id: Optional[int] = Field(None,gt=0)
    notes: Optional[str] = Field(None,max_length=5000)


@router.post('/legacy/buyers/{identity}', dependencies=[Depends(confirm_database)])
def update_buyer(identity: int, change: BuyerChange, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM buyers WHERE id=?',(identity,)).fetchone()
        if not row:
            raise HTTPException(404,'Buyer does not exist')
        before = [row[field] for field in BUYER_FIELDS]
        submitted = change.model_dump()
        submitted['interests'] = json.dumps(change.interests,ensure_ascii=False,separators=(',',':'))
        submitted['blocked_reason'] = (change.blocked_reason or 'Blocked by admin') if change.status=='blocked' else None
        after = [submitted[field] for field in BUYER_FIELDS]
        if before == after:
            return {'changed':False}
        check_version(change.version,before)
        if change.port_code and not conn.execute('SELECT 1 FROM freight_lanes WHERE code=?',(change.port_code,)).fetchone():
            raise HTTPException(422,'Select a valid destination port')
        if change.am_user_id and not conn.execute('SELECT 1 FROM users WHERE id=? AND active=1',(change.am_user_id,)).fetchone():
            raise HTTPException(422,'Select an active account manager')
        enforce_action(conn,'buyer_requirement_approval',f'buyer:{identity}',user['id'],[change.version,version(after)])
        conn.execute('UPDATE buyers SET '+','.join(field+'=?' for field in BUYER_FIELDS)+' WHERE id=?', (*after,identity))
        record(conn,user,'Buyer profile updated',identity,before,after)
        return {'changed':True}


class ContactChange(StrictModel):
    version: Optional[str] = Field(None,pattern=r'^[a-f0-9]{64}$')
    name: str = Field(min_length=1,max_length=200)
    email: str = Field(max_length=254,pattern=r'^\S+@\S+\.\S+$')
    title: Optional[str] = Field(None,max_length=80)
    language: Literal['EN','DE','FR','AR']
    register_name: Literal['Formal','Informal'] = Field(validation_alias='register')


@router.post('/legacy/buyers/{buyer_id}/contacts', dependencies=[Depends(confirm_database)])
def add_contact(buyer_id: int, change: ContactChange, user=Depends(admin)):
    return save_contact(buyer_id, change, None, user)


@router.post('/legacy/buyers/{buyer_id}/contacts/{identity}', dependencies=[Depends(confirm_database)])
def update_contact(buyer_id: int, identity: int, change: ContactChange, user=Depends(admin)):
    return save_contact(buyer_id, change, identity, user)


def save_contact(buyer_id, change, identity, user):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        buyer = conn.execute('SELECT status FROM buyers WHERE id=?',(buyer_id,)).fetchone()
        if not buyer or buyer['status']=='blocked':
            raise HTTPException(409,'Select an existing, unblocked buyer')
        current = None
        if identity is not None:
            current = conn.execute('SELECT name,email,language,register FROM contacts WHERE id=? AND buyer_id=?',
                                   (identity,buyer_id)).fetchone()
            if not current:
                raise HTTPException(404,'Contact does not belong to this buyer')
        before = list(current) if current else []
        after = [change.name,change.email.lower(),change.language,change.register_name]
        if before == after:
            return {'changed':False}
        if identity is not None:
            check_version(change.version,before)
        if conn.execute('SELECT 1 FROM contacts WHERE buyer_id=? AND lower(email)=? AND id<>?',
                        (buyer_id,after[1],identity or -1)).fetchone():
            raise HTTPException(409,'That address is already a contact of this buyer')
        enforce_action(conn,'buyer_requirement_approval',f'buyer-contact:{buyer_id}:{identity or "new"}',
                       user['id'],[version(before),version([after,change.title])])
        if identity is None:
            identity = conn.execute('INSERT INTO contacts(buyer_id,name,email,language,register,title,primary_contact) VALUES(?,?,?,?,?,?,0)',
                                    (buyer_id,*after,change.title)).lastrowid
        else:
            conn.execute('UPDATE contacts SET name=?,email=?,language=?,register=? WHERE id=? AND buyer_id=?',
                         (*after,identity,buyer_id))
        record(conn,user,'Buyer contact updated',identity,before,after)
        return {'changed':True}


class VendorCreate(StrictModel):
    name: str = Field(min_length=1,max_length=300)
    city: str = Field(max_length=200)
    website: Optional[str] = Field(None,max_length=1000)
    email: Optional[str] = Field(None,max_length=254,pattern=r'^\S+@\S+\.\S+$')
    phone: Optional[str] = Field(None,max_length=80)
    business_type: str = Field(min_length=1,max_length=80)
    product_lines: list[str] = Field(max_length=100)
    notes: Optional[str] = Field(None,max_length=5000)


@router.post('/legacy/vendors', dependencies=[Depends(confirm_database)])
def create_vendor(change: VendorCreate, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT 1 FROM vendors WHERE lower(name)=lower(?)',(change.name,)).fetchone():
            raise HTTPException(409,'A supplier with that name already exists')
        proposed = change.model_dump(mode='json')
        enforce_action(conn,'supplier_qualification','new-vendor',user['id'],version(proposed))
        code = key(change.name)[:5].upper()+'-'+secrets.token_hex(4).upper()
        identity = conn.execute("""INSERT INTO vendors(code,name,city,website,email,phone,business_type,
            product_lines,notes,status) VALUES(?,?,?,?,?,?,?,?,?,'prospect')""",
            (code,change.name,change.city,change.website,change.email,change.phone,change.business_type,
             json.dumps(change.product_lines),change.notes)).lastrowid
        record(conn,user,'Supplier prospect created',identity,[],['prospect'])
        return {'changed':True}


class BuyerCreate(StrictModel):
    name: str = Field(min_length=1,max_length=300)
    country: Optional[str] = Field(None,max_length=200)
    city: Optional[str] = Field(None,max_length=200)
    port_code: Optional[str] = Field(None,max_length=80)
    industry: Optional[str] = Field(None,max_length=200)
    interests: list[str] = Field(max_length=100)
    choice_pref: Literal['mixed','1st','2nd']
    min_order_pcs: Optional[int] = Field(None,ge=0)
    incoterm: Literal['CFR','FOB']
    contact: ContactChange


@router.post('/legacy/buyers', dependencies=[Depends(confirm_database)])
def create_buyer(change: BuyerCreate, user=Depends(admin)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT 1 FROM buyers WHERE lower(name)=lower(?)',(change.name,)).fetchone():
            raise HTTPException(409,'A buyer with that name already exists')
        port_code = change.port_code or None
        port = None
        if port_code:
            port = conn.execute('SELECT country FROM freight_lanes WHERE code=?',(port_code,)).fetchone()
            if not port:
                raise HTTPException(422,'Select a valid destination port')
        if change.country is not None:
            country = countries().get(normalized(change.country))
            if not country:
                raise HTTPException(422,'Enter a recognized buyer country')
            country_name = country['name']
        elif port and port['country'].strip():
            # Older clients sent only the port from which the country was inferred.
            country_name = port['country']
        else:
            raise HTTPException(422,'Buyer country is required when no destination port is selected')
        enforce_action(conn,'buyer_requirement_approval','new-buyer',user['id'],version(change.model_dump(mode='json')))
        identity = conn.execute("""INSERT INTO buyers(name,country,city,port_code,industry,interests,
            choice_pref,min_order_pcs,incoterm,language,am_user_id,status,is_demo)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'active',0)""",
            (change.name,country_name,change.city,port_code,change.industry,
             json.dumps(change.interests),change.choice_pref,change.min_order_pcs,change.incoterm,
             change.contact.language,user['id'])).lastrowid
        conn.execute('INSERT INTO contacts(buyer_id,name,title,email,language,register) VALUES(?,?,?,?,?,?)',
                     (identity,change.contact.name,change.contact.title,change.contact.email.lower(),
                      change.contact.language,change.contact.register_name))
        record(conn,user,'Buyer account created',identity,[],['active'])
        return {'changed':True}


class ActivityCreate(StrictModel):
    request_id: str = Field(pattern=r'^[a-f0-9-]{36}$')
    kind: Literal['purchase','rfq']
    line: str = Field(min_length=1,max_length=200)
    qty: Optional[int] = Field(None,ge=0)
    at: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    note: Optional[str] = Field(None,max_length=5000)


@router.post('/legacy/buyers/{identity}/activity', dependencies=[Depends(confirm_database)])
def add_buyer_activity(identity: int, change: ActivityCreate, user=Depends(admin)):
    from datetime import date
    try:
        date.fromisoformat(change.at)
    except ValueError:
        raise HTTPException(422,'Select a valid activity date')
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        buyer = conn.execute('SELECT status FROM buyers WHERE id=?',(identity,)).fetchone()
        if not buyer or buyer['status']=='blocked':
            raise HTTPException(409,'Select an existing, unblocked buyer')
        if conn.execute("""SELECT 1 FROM discovery_activity WHERE action='Buyer activity recorded'
            AND json_extract(detail,'$.request_id')=?""",(change.request_id,)).fetchone():
            return {'changed':False}
        enforce_action(conn,'buyer_requirement_approval',f'buyer-activity:{identity}',user['id'],
                       version(change.model_dump(mode='json')))
        event = conn.execute('INSERT INTO buyer_events(buyer_id,kind,line,qty,at,note) VALUES(?,?,?,?,?,?)',
                             (identity,change.kind,change.line,change.qty,change.at,change.note)).lastrowid
        conn.execute('INSERT INTO discovery_activity(actor,action,detail,at) VALUES(?,?,?,?)',
                     (user['email'],'Buyer activity recorded',
                      json.dumps({'buyer_id':identity,'event_id':event,'request_id':change.request_id}),now()))
        return {'changed':True}
