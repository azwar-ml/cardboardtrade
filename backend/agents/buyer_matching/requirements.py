import json,re
from fastapi import HTTPException
from .models import Requirement
from .normalization import normalize
from .storage import digest,dump,now,audit
from agents.buyer_intent.sources import load,buyer_access
from agents.buyer_discovery.geography import buyer_row_block

def owner(c,buyer,u,rfq_id=None):
    b=c.execute('SELECT id,name,is_demo,status FROM buyers WHERE id=?',(buyer,)).fetchone()
    if not b or b['is_demo'] or b['status']=='blocked':raise HTTPException(422,'A genuine, unblocked existing buyer is required')
    if not buyer_access(c,buyer,u,rfq_id):raise HTTPException(403,'Buyer belongs to another account')
    blocked=buyer_row_block(c,buyer)
    if blocked:raise HTTPException(422,blocked)
    return dict(b)

def source(c,kind,id,u):
    if u['role']=='supplier_manager' and kind!='rfq':raise HTTPException(403,'Supplier Managers can match assigned buyer RFQs only')
    if kind in ('rfq','enquiry'):
        s=load(c,kind,id,u)
        if not s.buyer_id:raise HTTPException(409,'Link a genuine buyer through the existing source workflow first')
        owner(c,s.buyer_id,u,id if kind=='rfq' else None)
        if kind=='rfq':
            if s.lifecycle!='Ready for Matching' or s.review_status!='Approved source requirements':raise HTTPException(409,'RFQ must have approved requirements and be Ready for Matching')
            out=[]
            for group in s.structured['requirement_sets']:
                d=group['draft']
                for i,item in enumerate(d['line_items']):
                    if i in group['rejected']:continue
                    dims=item.get('dimensions') or {};dimension=dims.get('raw')
                    if not dimension and dims:
                        vals=[dims.get(k) for k in ('length_mm','width_mm','height_mm') if dims.get(k) is not None];dimension=' x '.join(str(v) for v in vals)+' mm' if len(vals)>=2 else None
                    raw=Requirement(buyer_id=s.buyer_id,product=item.get('product_name') or 'Unspecified product',material=item.get('material'),gsm=item.get('gsm'),dimensions=dimension,quantity=item.get('quantity'),unit=item.get('unit') or '',delivery_location=d.get('delivery_location'),delivery_date=(d.get('required_delivery_date') or item.get('delivery_date') or '').split('T')[0] or None,budget=d.get('budget'),currency=d.get('currency'),special_requirements=d.get('special_requirements',[]),evidence=item.get('evidence') or d.get('evidence') or [{'source':'rfq:'+id,'quote':s.text[:1000]}])
                    out.append((str(group['extraction_id'])+':'+str(i),raw))
            return s.source_version,out
        from agents.buyer_intent.rules import analyze
        from agents.buyer_intent.models import Settings as IntentSettings
        assessment,*_=analyze(s,IntentSettings());return s.source_version,[('0',from_fields(s.buyer_id,assessment.model_dump(mode='json')['extracted_requirements']))]
    if kind=='intent':
        from agents.buyer_intent.api import handoff
        contract=handoff(int(id),u);owner(c,contract.buyer_id,u)
        fields=[r.model_dump(mode='json') for r in contract.requirements]
        prefixes=sorted({r['field'].split('.')[0] for r in fields if r['field'].startswith('item_')}) or ['']
        out=[]
        for p in prefixes:
            selected=[{**r,'field':r['field'].split('.')[-1]} for r in fields if '.' not in r['field'] or r['field'].startswith(p+'.')]
            out.append((p or '0',from_fields(contract.buyer_id,selected)))
        reviews=c.execute('SELECT max(id) FROM buyer_intent_reviews WHERE assessment_id=?',(id,)).fetchone()[0]
        return digest({'source':contract.source_version,'review':reviews}),out
    raise HTTPException(422,'Unsupported requirement source')

def from_fields(buyer,fields):
    values={r['field']:r['value'] for r in fields};evidence=[e for r in fields for e in r.get('evidence',[])]
    unit=next((r.get('unit') for r in fields if r['field']=='quantity'),None) or values.get('quantity_unit')
    dims=values.get('dimensions');dimunit=next((r.get('unit') for r in fields if r['field']=='dimensions'),None)
    if dims and dimunit and re.fullmatch(r'[\d. x]+',str(dims)):dims=str(dims)+' '+dimunit
    return Requirement(buyer_id=buyer,product=str(values.get('product') or 'Unspecified product'),material=values.get('material'),grade=values.get('grade'),gsm=values.get('gsm'),dimensions=dims,quantity=values.get('quantity'),unit=unit or '',delivery_location=values.get('delivery_location'),delivery_date=str(values['delivery_date']).split('T')[0] if values.get('delivery_date') else None,budget=values.get('budget'),currency=values.get('currency'),evidence=evidence[:40])

def save(c,req,kind,id,key,version,u,approved=False):
    owner(c,req.buyer_id,u,id if kind=='rfq' else None)
    try:normalized=normalize(req)
    except ValueError as e:raise HTTPException(422,str(e))
    if not any(e.quote and e.quote.strip() for e in req.evidence):raise HTTPException(422,'Original buyer/source evidence quotation is required')
    c.execute('INSERT OR IGNORE INTO buyer_match_requirements(buyer_id,source_type,source_id,source_key,source_version,payload,normalized,status,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(req.buyer_id,kind,str(id),key,version,req.model_dump_json(),dump(normalized),'Approved' if approved else 'Needs Review',u['id'],now()))
    row=c.execute('SELECT * FROM buyer_match_requirements WHERE source_type=? AND source_id=? AND source_key=? AND source_version=?',(kind,str(id),key,version)).fetchone()
    audit(c,u['id'],'Requirement prepared for matching',row['id'],{'source_type':kind,'source_id':str(id)})
    return dict(row)

def get(c,id,u):
    row=c.execute('SELECT * FROM buyer_match_requirements WHERE id=?',(id,)).fetchone()
    if not row:raise HTTPException(404,'Requirement not found')
    d=dict(row);buyer=owner(c,d['buyer_id'],u,d['source_id'] if d['source_type']=='rfq' else None);d['buyer_name']=buyer['name'];d['payload']=json.loads(d['payload']);d['normalized']=json.loads(d['normalized']);d['stale']=False
    d['review_version']=c.execute('SELECT COALESCE(max(id),0) FROM buyer_match_requirement_reviews WHERE requirement_id=?',(id,)).fetchone()[0]
    if d['source_type']!='manual':
        try:v,_=source(c,d['source_type'],d['source_id'],u);d['stale']=v!=d['source_version']
        except (HTTPException,ValueError):d['stale']=True
    return d

def available(c,u):
    out=[]
    for kind,sql in [('rfq',"SELECT rfq_id id FROM buyer_rfq_workflow WHERE state='Ready for Matching'"),('intent',"SELECT DISTINCT assessment_id id FROM buyer_intent_reviews WHERE action='Approved'"),('enquiry',"SELECT id FROM enquiries WHERE lower(COALESCE(subject,''))!='selling request'")]:
        for r in c.execute(sql+' LIMIT 100'):
            try:v,items=source(c,kind,str(r['id']),u);out.append({'source_type':kind,'source_id':str(r['id']),'source_version':v,'items':len(items)})
            except (HTTPException,ValueError,TypeError):continue
    return out
