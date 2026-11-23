"""Read-only catalog and Stock Monitor eligibility. Legacy items lack publication provenance."""
import json,datetime as dt
from agents.supplier_stock_monitor import domain
from .storage import digest,now
from .normalization import number

def offers(c,config,at=None):
    at=at or domain.timestamp(now());out=[]
    for row in c.execute('SELECT * FROM catalog_products ORDER BY id'):
        row=dict(row);data=json.loads(row['data']);source=json.loads(row['source']);blocked=[];uncertain=[]
        published=c.execute("""SELECT r.job_id,j.vendor_id FROM catalog_rows r
            JOIN catalog_jobs j ON j.id=r.job_id
            WHERE r.id=? AND r.published_id=? AND r.status='Published'""",
            (row['row_id'],row['id'])).fetchone()
        proof=published and c.execute("SELECT id FROM catalog_audit WHERE row_id=? AND job_id=? AND action='Published'",
            (row['row_id'],published['job_id'])).fetchone()
        if source.get('demo') is not False or source.get('identity_error') or not source.get('content_sha256') or not published or not proof:blocked.append('Missing genuine Admin-published catalog provenance')
        if published and (published['vendor_id'] != row['vendor_id'] or source.get('job_id') != published['job_id'] or source.get('row_id') != row['row_id']):
            blocked.append('Catalog provenance does not match supplier, import or source row')
        vendor=c.execute('SELECT id,name,status FROM vendors WHERE id=?',(row['vendor_id'],)).fetchone()
        if not vendor:blocked.append('Supplier is unavailable')
        else:blocked.extend(domain.eligibility(c,row['vendor_id']))
        watch=c.execute('SELECT id FROM stock_watch WHERE catalog_id=? AND vendor_id=?',(row['id'],row['vendor_id'])).fetchone();fresh={'state':'Awaiting supplier confirmation','age_days':None};confirmed=False
        record=None
        if watch:
            record=domain.inventory(c,watch['id']);data=record['data'];fresh=domain.freshness(c,record,at)
            message=c.execute("""SELECT id FROM stock_messages WHERE id=? AND vendor_id=?
                AND direction='incoming' AND simulated=0 AND status!='Quarantined'""",
                (record['source_message_id'],row['vendor_id'])).fetchone()
            proposal=c.execute("SELECT id FROM stock_proposals WHERE watch_id=? AND message_id=? AND status='Approved'",(watch['id'],record['source_message_id'])).fetchone()
            confirmed=bool(message and proposal and fresh['confirmed_stock'] and record['base_version']==record['base_version_current'])
            if not message or not proposal:uncertain.append('No genuine approved supplier stock confirmation evidence')
            if fresh['age_days'] is not None and (fresh['age_days']<0 or fresh['age_days']>=config.fresh_days):confirmed=False;uncertain.append('Confirmation is outside matching freshness limit')
        if not confirmed:uncertain.append('Requires stock reconfirmation: '+fresh['state'])
        validity=data.get('valid_until')
        if not validity:uncertain.append('Offer validity is unknown')
        else:
            try:
                expiry=domain.timestamp(validity)+(dt.timedelta(days=1) if 'T' not in validity and ' ' not in validity else dt.timedelta())
                if expiry<=at:blocked.append('Offer expired')
            except ValueError:blocked.append('Invalid offer validity')
        if data.get('availability')=='Unavailable':blocked.append('Supplier reports unavailable inventory')
        price_fresh=False
        if record and data.get('price_confirmed_at'):
            try:price_fresh=0<=(at-domain.timestamp(data['price_confirmed_at'])).total_seconds()<config.fresh_days*86400
            except ValueError:pass
        if not data.get('quantity_unit'):uncertain.append('Quantity unit is unknown')
        normalized_dims=[data.get(k) for k in ('length_mm','width_mm','height_mm')]
        normalized_dims=[str(x) for x in normalized_dims if x is not None]
        offer={'catalog_id':row['id'],'vendor_id':row['vendor_id'],'supplier':vendor['name'] if vendor else 'Unavailable supplier','product':data.get('name','Unknown product'),'material':data.get('board'),'grade':data.get('grade'),'gsm':data.get('gsm'),'dimensions_mm':normalized_dims or None,'quantity':data.get('quantity'),'unit':data.get('quantity_unit'),'moq':data.get('moq'),'lead_days':data.get('lead_days'),'location':data.get('location'),'valid_until':validity,'price':data.get('price') if price_fresh else None,'currency':data.get('currency') if price_fresh else None,'price_unit':data.get('price_unit') if price_fresh else None,'freshness':fresh,'source':source,'stock_evidence':{'watch_id':watch['id'] if watch else None,'message_id':record['source_message_id'] if record else None,'confirmed_at':record['last_confirmed_at'] if record else None},'blocked':blocked,'uncertain':uncertain,'verified':not blocked and confirmed and not uncertain,'original':data}
        offer['version']=digest({'product':row,'watch':record,'freshness':fresh['state'],'blocked':blocked,'uncertain':uncertain,'price_fresh':price_fresh})
        out.append(offer)
    return out

def version(data):
    # Durable inventory/source event generation prevents reusing approvals after reversions.
    from .storage import connection
    with connection() as c:generation=c.execute("SELECT COALESCE(max(id),0) FROM buyer_match_events WHERE kind LIKE 'inventory.%' OR kind LIKE 'stock.%' OR kind LIKE 'supplier.%' OR kind LIKE 'qualification.%'").fetchone()[0]
    return digest({'offers':[(d['catalog_id'],d['version']) for d in data],'generation':generation})
def status(c,config):
    data=offers(c,config)
    return {'code':'VERIFIED_INVENTORY_AVAILABLE' if any(o['verified'] for o in data) else 'NO_VERIFIED_INVENTORY','eligible':sum(o['verified'] for o in data),'catalog_products':len(data),'excluded_legacy_items':c.execute('SELECT count(*) FROM items').fetchone()[0],'blocked':sum(bool(o['blocked']) for o in data),'awaiting_confirmation':sum(not o['blocked'] and not o['verified'] for o in data),'message':'Only genuine published catalog offers with reviewed supplier identity and fresh approved stock evidence qualify. Import, approve and verify a genuine supplier catalog; legacy items are not provenance-verified.'}
