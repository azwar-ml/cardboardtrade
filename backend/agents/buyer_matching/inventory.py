"""Read-only catalog and Stock Monitor eligibility. Legacy items lack publication provenance."""
import json,datetime as dt
from agents.supplier_stock_monitor import domain
from .storage import digest,now
from .normalization import number

def offers(c,config,at=None):
    at=at or domain.timestamp(now());out=[]
    links={}
    portal_stock={}
    suppliers={}  # supplier row and eligibility reasons depend only on the supplier, so read them once per supplier, not once per product
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_catalog_stock_links'").fetchone():
        links=dict(c.execute('SELECT catalog_id,stock_id FROM supplier_catalog_stock_links'))
        if links:
            from agents.supplier_discovery.portal import eligible_stock
            portal_stock={item['id']:item for item in eligible_stock(c,at,config.fresh_days)}
    publication = {row['published_id']: row for row in c.execute("""SELECT r.published_id,r.job_id,j.vendor_id,
        a.row_id IS NOT NULL proof
        FROM catalog_products p JOIN catalog_rows r ON p.row_id=r.id AND p.id=r.published_id
        JOIN catalog_jobs j ON j.id=r.job_id
        LEFT JOIN (SELECT DISTINCT row_id, job_id FROM catalog_audit WHERE action='Published') a
            ON a.row_id=r.id AND a.job_id=r.job_id
        WHERE r.status='Published'""")}
    watches = {}
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_watch'").fetchone():
        for row in c.execute("""SELECT w.*,
            EXISTS(SELECT 1 FROM stock_messages m WHERE m.id=w.source_message_id AND m.vendor_id=w.vendor_id
                AND m.direction='incoming' AND m.simulated=0 AND m.status!='Quarantined') genuine_message,
            EXISTS(SELECT 1 FROM stock_proposals sp WHERE sp.watch_id=w.id AND sp.message_id=w.source_message_id
                AND sp.status='Approved') approved_confirmation
            FROM stock_watch w WHERE w.catalog_id IS NOT NULL"""):
            watch = dict(row)
            has_message = watch.pop('genuine_message')
            has_confirmation = watch.pop('approved_confirmation')
            watches[watch['catalog_id'], watch['vendor_id']] = (watch, has_message, has_confirmation)
    read_freshness = domain.catalog_freshness_reader(c, at) if watches else None
    for row in c.execute('SELECT * FROM catalog_products ORDER BY id'):
        row=dict(row);data=json.loads(row['data']);source=json.loads(row['source']);blocked=[];uncertain=[]
        published = publication.get(row['id'])
        proof = published and published['proof']
        if source.get('demo') is not False or source.get('identity_error') or not source.get('content_sha256') or not published or not proof:blocked.append('Missing genuine Admin-published catalog provenance')
        if published and (published['vendor_id'] != row['vendor_id'] or source.get('job_id') != published['job_id'] or source.get('row_id') != row['row_id']):
            blocked.append('Catalog provenance does not match supplier, import or source row')
        portal=row['id'] in links  # stock linked to the Supplier Portal uses the portal identity rule (domain.eligibility)
        if (row['vendor_id'],portal) not in suppliers:
            found=c.execute('SELECT id,name,status FROM vendors WHERE id=?',(row['vendor_id'],)).fetchone()
            suppliers[(row['vendor_id'],portal)]=(found,domain.eligibility(c,row['vendor_id'],portal_stock=portal) if found else None)
        vendor,reasons=suppliers[(row['vendor_id'],portal)]
        if not vendor:blocked.append('Supplier is unavailable')
        else:blocked.extend(reasons)
        if row['id'] in links:
            stock=portal_stock.get(links[row['id']])
            if stock and stock['vendor_id']!=row['vendor_id']:stock=None
            if stock:
                from agents.supplier_discovery.onboarding import identity
                if identity(stock['product'])!=identity(data.get('name','')):stock=None
            if not stock:blocked.append('Linked portal stock no longer has current verification')
            unit = None
            if stock:
                unit = stock.get('unit') or 'pieces'
                unit = 'piece' if unit == 'pieces' else unit
                dimensions = {key: stock.get(key) for key in ('length_mm', 'width_mm', 'height_mm')}
                if not all(dimensions.values()):
                    dimensions = {key: stock['product_info'].get(key) for key in dimensions}
                data.update(
                    quantity=stock['quantity'], quantity_unit=unit, moq=stock['moq'], price=stock['price'],
                    currency=stock['currency'], price_unit=unit, location=stock['warehouse'],
                    lead_days=stock.get('lead_days'), valid_until=stock['valid_until'],
                    availability='Supplier reported stock', price_confirmed_at=stock['confirmed'], **dimensions,
                )
            verified=bool(stock and not blocked)
            freshness={'state':'Confirmed' if verified else 'Requires stock reconfirmation',
                       'age_days':(at.date()-dt.date.fromisoformat(stock['confirmed'])).days if stock else None}
            offer={'catalog_id':row['id'],'vendor_id':row['vendor_id'],'supplier':vendor['name'] if vendor else 'Unavailable supplier',
                   'product':data.get('name','Unknown product'),'material':data.get('board'),'grade':data.get('grade'),'gsm':data.get('gsm'),
                   'dimensions_mm':[str(data[k]) for k in ('length_mm','width_mm','height_mm') if data.get(k) is not None] or None,
                   'quantity':stock['quantity'] if stock else None,'unit':unit,'moq':data.get('moq'),
                   'lead_days':data.get('lead_days'),'location':data.get('location'),'valid_until':data.get('valid_until'),
                   'price':stock['price'] if verified else None,'currency':stock['currency'] if verified else None,
                   'price_unit':unit if verified else None,'freshness':freshness,'source':source,
                   'stock_evidence':{'watch_id':None,'message_id':None,'confirmed_at':stock['confirmed'] if stock else None,
                                     'portal_stock_id':links[row['id']],'portal_revision_id':stock['revision_id'] if stock else None},
                   'blocked':blocked,'uncertain':[],'verified':verified,'original':data}
            offer['version']=digest({'product':row,'portal_stock':stock,'blocked':blocked})
            out.append(offer)
            continue
        watch, message, proposal = watches.get((row['id'], row['vendor_id']), (None, False, False))
        fresh={'state':'Awaiting supplier confirmation','age_days':None};confirmed=False
        record=None
        if watch:
            record=domain.catalog_inventory(watch,row);data=record['data'];fresh=read_freshness(record)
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
def status(c,config,data=None):
    if data is None:data=offers(c,config)
    return {'code':'VERIFIED_INVENTORY_AVAILABLE' if any(o['verified'] for o in data) else 'NO_VERIFIED_INVENTORY','eligible':sum(o['verified'] for o in data),'catalog_products':len(data),'excluded_legacy_items':c.execute('SELECT count(*) FROM items').fetchone()[0],'blocked':sum(bool(o['blocked']) for o in data),'awaiting_confirmation':sum(not o['blocked'] and not o['verified'] for o in data),'message':'Only genuine published catalog offers with reviewed supplier identity and fresh approved stock evidence qualify. Import, approve and verify a genuine supplier catalog; legacy items are not provenance-verified.'}
