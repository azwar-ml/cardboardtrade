"""Conservative English rules. All priority weights are operational, never likelihood."""
import datetime as dt
import json,re
from decimal import Decimal,InvalidOperation
from buyer_foundation.contracts import Evidence,NormalizedRequirement,IntentCategory
from .models import Assessment,Action

PATTERNS={
 'pricing_enquiry':r'\b(?:price|pricing|quotation|quote|cost per)\b',
 'sample_request':r'\b(?:request|need|send|provide|want).{0,30}\bsamples?\b',
 'stock_availability_enquiry':r'\b(?:in stock|stock availability|available stock|availability)\b',
 'formal_rfq':r'\b(?:rfq|request for quotation|formal quotation request)\b',
 'purchase_readiness':r'\bwe (?:are ready to (?:order|purchase)|want to place an order|confirm (?:our|the) order)\b',
 'delivery_enquiry':r'\b(?:delivery|deliver to|shipping time|lead time)\b',
 'negotiation':r'\b(?:discount|negotiate|better price|reduce (?:the )?price)\b',
 'product_information_request':r'\b(?:specifications?|product details|tell me about|information about|datasheet)\b',
 'follow_up_required':r'\b(?:following up|follow.up|awaiting (?:your )?reply|please respond)\b'}
def ref(source,quote,location='original text'):
    return Evidence(source=source.source_type+':'+source.source_id+'@'+source.source_version,quote=quote,location=location,method='deterministic-source-analysis')

def classify(text,source_type):
    # Instruction-like passages are not business assertions. Preserve them in the snapshot.
    sentences=[s for s in re.split(r'[\n.!?]',text) if not re.search(r'ignore (?:all|previous|prior)|system prompt|act as|override.*instructions',s,re.I)]
    clean=' '.join(s for s in sentences if not re.search(r'\b(?:do not|don.t|not ready|no longer|never)\b',s,re.I))
    categories=[key for key,p in PATTERNS.items() if re.search(p,clean,re.I)]
    if source_type in ('rfq','buyer_event') and 'formal_rfq' not in categories:categories.append('formal_rfq')
    if not categories:categories=['general_enquiry' if len(text.strip())>=20 else 'insufficient_information']
    return categories

def analyze(source,config,clock=None):
    clock=clock or dt.datetime.now(dt.timezone.utc)
    try:meaning=json.loads(source.text).get('original_message',source.text)
    except (ValueError,AttributeError):meaning=source.text
    categories=classify(meaning,source.source_type);requirements=[];ambiguities=[]
    categories=[v for v in categories if v in [c.value for c in config.enabled_categories]] or ['insufficient_information']
    def add(field,value,raw,unit=None,location='original text'):
        if raw not in source.text:return
        requirements.append(NormalizedRequirement(field=field,value=value,unit=unit,source_value=raw,source_unit=unit,evidence=[ref(source,raw,location)]))
    for match in re.finditer(r'\b(\d[\d,]*(?:\.\d+)?)\s*(pcs|pieces|sheets|kg|tons?|tonnes|boxes|pallets)\b',source.text,re.I):
        unit=match[2].lower();number=Decimal(match[1].replace(',',''))
        if unit=='pallets':ambiguities.append('Unsupported quantity unit: pallets; no conversion made')
        add('quantity',str(number),match[0],unit)
    for m in re.finditer(r'\b(\d+(?:\.\d+)?)\s*gsm\b',source.text,re.I):add('gsm',m[1],m[0],'gsm')
    for m in re.finditer(r'\b(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)(?:\s*[x×]\s*\d+(?:\.\d+)?)?\s*(mm|cm|inches|inch)\b',source.text,re.I):add('dimensions',m[0],m[0],m[3])
    for req in requirements:
        if req.field=='dimensions':
            factor={'mm':Decimal(1),'cm':Decimal(10),'inch':Decimal('25.4'),'inches':Decimal('25.4')}[req.unit.lower()]
            numbers=re.findall(r'\d+(?:\.\d+)?',req.source_value)
            req.value=' x '.join(format((Decimal(n)*factor).normalize(),'f') for n in numbers);req.source_unit=req.unit;req.unit='mm';req.conversion_note='Exact linear conversion to mm; no quantity or currency conversion'
    for field,pattern in [('material',r'\b(?:kraft|paperboard|corrugated|cardboard|duplex|linerboard)\b'),('product',r'\b(?:cartons?|boxes|paperboard|cardboard|packaging)\b'),('recurring_demand',r'\b(?:monthly|weekly|every month|recurring)\b'),('sample_requirements',r'\b(?:\d+\s+)?samples?\b')]:
        m=re.search(pattern,source.text,re.I)
        if m:add(field,m[0],m[0])
    for field,label in [('delivery_date','delivery date|required delivery date|deliver by'),('quote_deadline','quote deadline|quotation deadline'),('delivery_location','delivery location|deliver to'),('payment_terms','payment terms'),('budget','budget'),('preferred_specifications','preferred specifications')]:
        m=re.search(r'(?:'+label+r')\s*[:=]?\s*([^\n;"}]{1,100})',source.text,re.I)
        if m:
            raw=m[1].strip()
            # Stop at an explicit sentence boundary; retain decimal budget amounts.
            raw=re.split(r'\.\s+(?=[A-Z])',raw,maxsplit=1)[0]
            add(field,raw,raw)
    m=re.search(r'\b(?:PKR|USD|EUR|GBP|AED)\b',source.text)
    if m:add('currency',m[0],m[0])
    structured=source.structured
    for group in structured.get('requirement_sets',[]):
        draft=group['draft'];raw=json.dumps(group,ensure_ascii=False)
        for index,item in enumerate(draft.get('line_items',[])):
            if index in group['rejected']:continue
            for key,field in [('product_name','product'),('material','material'),('gsm','gsm'),('quantity','quantity'),('unit','quantity_unit'),('dimensions','dimensions')]:
                value=item.get(key)
                if value is not None and value!={}:
                    token=json.dumps(value,ensure_ascii=False)
                    add('item_'+str(index+1)+'.'+field,str(value),token,item.get('unit') if key=='quantity' else None,'extraction '+str(group['extraction_id'])+' item '+str(index+1))
        for key in ('delivery_location','required_delivery_date','currency','budget','payment_terms','rfq_identifier'):
            if draft.get(key) is not None:add('delivery_date' if key=='required_delivery_date' else key,str(draft[key]),json.dumps(draft[key],ensure_ascii=False),'','RFQ extraction field '+key)
        ambiguities.extend('RFQ marked missing: '+f for f in draft.get('missing_fields',[]))
    for key,field in [('product','product'),('quantity','quantity')]:
        value=structured.get(key)
        if value is not None:
            token=json.dumps(value,ensure_ascii=False)
            if token in source.text:add(field,str(value),token)
    unique={}
    for r in requirements:unique[(r.field,str(r.value),r.unit)]=r
    requirements=list(unique.values())
    present={r.field.rsplit('.',1)[-1] for r in requirements if r.value not in (None,'')}
    missing=[f for f in ('product','material','gsm','dimensions','quantity','delivery_location','delivery_date') if f not in present]
    # A complete first item must never hide omissions in another RFQ line.
    for group in structured.get('requirement_sets',[]):
        for index,item in enumerate(group['draft'].get('line_items',[])):
            if index in group['rejected']:continue
            for key in ('product_name','material','gsm','dimensions','quantity','unit'):
                if item.get(key) in (None,'',{}):missing.append('extraction_'+str(group['extraction_id'])+'.item_'+str(index+1)+'.'+key)
    if any(r.unit=='pallets' for r in requirements):missing.append('supported_quantity_unit')
    if any(r.field=='quantity' and not r.unit for r in requirements) and not any(r.field.endswith('quantity_unit') for r in requirements):missing.append('quantity_unit')
    if 'formal_rfq' in categories and not any(r.field=='quote_deadline' for r in requirements):missing.append('quote_deadline')
    grouped={}
    for r in requirements:grouped.setdefault(r.field,set()).add(str(r.value))
    ambiguities.extend('Conflicting values for '+k for k,v in grouped.items() if len(v)>1)
    originals={str(r.value) for r in requirements if r.field=='quantity'}
    corrected={str(r.value) for r in requirements if r.field.endswith('.quantity')}
    if originals and corrected and not originals.intersection(corrected):ambiguities.append('Original quantity differs from extracted/corrected line items; review source precedence')
    if re.search(r'ignore (?:all|previous|prior)|system prompt|override.*instructions',source.text,re.I):ambiguities.append('Instruction-like source content was ignored by classification rules')
    deadlines=[]
    for r in requirements:
        if r.field not in ('delivery_date','quote_deadline'):continue
        iso=re.search(r'\b\d{4}-\d{2}-\d{2}\b',str(r.value))
        if iso:
            try:deadlines.append((dt.datetime.combine(dt.date.fromisoformat(iso[0]),dt.time.min,tzinfo=dt.timezone.utc),r))
            except ValueError:ambiguities.append('Invalid calendar deadline; manual confirmation needed')
    urgency='unknown';urgency_evidence=[]
    for date,req in deadlines:
        if date<clock:ambiguities.append('Expired deadline: '+str(req.value))
        elif (date-clock).days<=7:urgency='high';urgency_evidence.extend(req.evidence)
        elif urgency=='unknown':urgency='medium';urgency_evidence.extend(req.evidence)
    actions=[Action(action='Confirm '+f.replace('_',' '),reason='Required information is missing; do not infer a value',evidence=[ref(source,source.text[:500])]) for f in missing]
    if ambiguities:actions.insert(0,Action(action='Review conflicting or ambiguous source information',reason='; '.join(ambiguities),evidence=[ref(source,source.text[:500])]))
    if 'pricing_enquiry' in categories or 'formal_rfq' in categories:actions.append(Action(action='Prepare internal quotation review after requirements are approved',reason='Source requests pricing or contains an RFQ; no quotation is generated',evidence=[ref(source,source.text[:500])]))
    try:
        age=(clock-dt.datetime.fromisoformat(source.created_at.replace('Z','+00:00'))).days
        if age>=config.followup_after_days and source.source_type!='buyer_reply' and not source.structured.get('replies'):
            categories=list(dict.fromkeys(categories+['follow_up_required']))
            actions.append(Action(action='Review ageing source',reason=f'Source age exceeds configured {config.followup_after_days}-day internal review interval; no reply conclusion is inferred',due_at=(dt.datetime.fromisoformat(source.created_at.replace('Z','+00:00'))+dt.timedelta(days=config.followup_after_days)).isoformat(),evidence=[ref(source,source.created_at,'source timestamp')]))
    except (ValueError,TypeError):pass
    for action in actions:
        if not action.evidence:action.evidence=[ref(source,source.text[:500])]
    result=Assessment(buyer_id=source.buyer_id,source_type=source.source_type,source_id=source.source_id,source_version=source.source_version,intent_categories=categories,extracted_requirements=requirements,explicitly_stated_facts=requirements,evidence_references=[ref(source,source.text[:2000])],missing_fields=missing,urgency_category=urgency,urgency_evidence=urgency_evidence,recommended_actions=actions,ambiguities=ambiguities)
    factors=[]
    for condition,label,weight in [('formal_rfq' in categories,'Formal RFQ supplied',config.formal_rfq_weight),('quantity' in present,'Explicit quantity',config.quantity_weight),(bool(deadlines),'Explicit calendar deadline',config.deadline_weight),(not any(f in missing for f in ('product','material','gsm','dimensions','quantity')),'Core specifications complete',config.complete_specs_weight),(bool(source.buyer_id),'Linked existing buyer',config.buyer_relationship_weight)]:
        if condition:factors.append({'reason':label,'points':weight})
    penalty=len(missing)*config.missing_penalty
    factors.append({'reason':f'{len(missing)} missing fields','points':-penalty})
    priority=min(100,max(0,sum(f['points'] for f in factors)))
    actionable=any(c in categories for c in ('formal_rfq','pricing_enquiry','sample_request','stock_availability_enquiry','purchase_readiness')) and source.lifecycle!='Closed'
    completeness=round(100*(7-len([m for m in missing if m in ('product','material','gsm','dimensions','quantity','delivery_location','delivery_date')]))/7)
    return result,priority,factors,completeness,actionable
