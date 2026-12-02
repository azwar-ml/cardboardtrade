"""Hard constraints precede ranking. Fuzzy terminology never changes eligibility."""
import datetime as dt,re
from decimal import Decimal,ROUND_FLOOR
from .normalization import number,quantity,material,material_match,material_key,terminology
from .models import Plan,Allocation
from agents.buyer_discovery.geography import buyer_market

COMPATIBLE={'Exact Compatible','Within Explicit Tolerance','Partial Quantity'}

def destination_parts(text):
    """Candidate country strings from a free-text delivery place, most specific country hint first."""
    raw=str(text or '').strip();parts=[p.strip() for p in raw.split(',') if p.strip()]
    words=raw.replace(',',' ').split()
    out=list(reversed(parts))+[raw]+[' '.join(words[-2:]),words[-1] if words else '']
    return list(dict.fromkeys(p for p in out if p))
def evaluate(req,offer,config,at=None):
    at=at or dt.datetime.now(dt.timezone.utc);failed=list(offer['blocked']);unknown=list(offer['uncertain']);checks=[];tolerated=False
    def compare(field,wanted,actual,tolerance=Decimal(0)):
        nonlocal tolerated
        if wanted is None:return
        if actual is None:unknown.append(field+' is missing from inventory');return
        if isinstance(wanted,list):
            valid=len(wanted)==len(actual) and all(abs(number(a)-number(b))<=tolerance for a,b in zip(wanted,actual));exact=len(wanted)==len(actual) and all(number(a)==number(b) for a,b in zip(wanted,actual))
        elif field=='gsm':valid=abs(number(wanted)-number(actual))<=tolerance;exact=number(wanted)==number(actual)
        else:valid=wanted==actual;exact=valid
        if not valid:failed.append(field+' hard constraint failed')
        else:checks.append(field+' meets requirement');tolerated=tolerated or not exact
    def form(text):
        if re.search(r'\b(cartons?|boxes|box)\b',text,re.I):return 'carton'
        if re.search(r'\b(rolls?|reels?)\b',text,re.I):return 'roll'
        if re.search(r'\b(sheets?|boards?|paperboard)\b',text,re.I):return 'sheet/board'
        return None
    requested_form,offered_form=form(req['product']),form(offer['product'])
    if requested_form and offered_form and requested_form!=offered_form:failed.append('Product form hard constraint failed')
    if not requested_form or not offered_form:unknown.append('Product form requires clarification; fuzzy wording cannot establish compatibility')
    validity=offer.get('valid_until')
    if validity:
        try:
            expiry=dt.datetime.fromisoformat(validity.replace('Z','+00:00'))
            if expiry.tzinfo is None:expiry=expiry.replace(tzinfo=dt.timezone.utc)
            if 'T' not in validity and ' ' not in validity:expiry+=dt.timedelta(days=1)
            if expiry<=at:failed.append('Offer validity has expired')
        except ValueError:failed.append('Invalid offer validity')
    else:unknown.append('Offer validity is missing')
    if not req.get('material'):unknown.append('Buyer material is unspecified')
    if req.get('material'):
        if not offer.get('material'):unknown.append('material is missing from inventory')
        else:
            verdict=material_match(req['material'],offer['material'])
            if verdict=='conflict':failed.append('material hard constraint failed (material families conflict)')
            elif verdict=='compatible':checks.append('material meets requirement')
            else:unknown.append('Material family cannot be confirmed from the stated board build')
    compare('grade',req.get('grade'),str(offer['grade']).strip().casefold() if offer.get('grade') else None)
    gt=number(req.get('gsm_tolerance') or 0);dtol=number(req.get('dimension_tolerance_mm') or 0)
    if gt>config.max_gsm_tolerance or dtol>config.max_dimension_tolerance_mm:failed.append('Requested tolerance exceeds approved matching policy')
    if req.get('gsm') is None:unknown.append('Buyer GSM is unspecified')
    if not req.get('dimensions_mm'):unknown.append('Buyer dimensions require clarification')
    compare('gsm',req.get('gsm'),offer.get('gsm'),gt);compare('dimensions',req.get('dimensions_mm'),offer.get('dimensions_mm'),dtol)
    if req.get('special_requirements'):unknown.append('Special requirements require explicit supplier evidence review')
    needed=number(req['quantity']);available=None;moq=None;unit=None
    try:
        available,unit=quantity(offer.get('quantity'),offer.get('unit'))
        if unit!=req['unit']:failed.append('Quantity unit bases differ; physical conversion is not authorized')
        if available<=0:failed.append('No available quantity')
        if offer.get('moq') is None:unknown.append('MOQ is unknown')
        else:
            moq,mu=quantity(offer['moq'],offer.get('moq_unit') or offer.get('unit'))
            if mu!=req['unit'] or moq>min(available,needed):failed.append('MOQ cannot be met by this allocation')
    except ValueError:unknown.append('Available quantity or unit is invalid')
    lead=offer.get('lead_days')
    if lead is None:unknown.append('Lead time requires confirmation')
    elif number(lead)!=number(lead).to_integral_value():unknown.append('Lead time must be whole days')
    if req.get('delivery_date'):
        required=dt.date.fromisoformat(req['delivery_date'])
        if required<at.date():failed.append('Buyer delivery deadline has expired')
        elif lead is not None and (at+dt.timedelta(days=float(number(lead)))).date()>required:failed.append('Supplier lead time misses required delivery date')
    # Door-to-door export: we deliver to the buyer's door, so the buyer's place need not equal the supplier lot's place.
    destination_ok=False
    if req.get('delivery_location'):
        allowed,reason,iso=None,'',None
        for part in destination_parts(req['delivery_location']):
            a,r,i=buyer_market(part)
            if i:allowed,reason,iso=a,r,i;break
        if iso is None:unknown.append('Delivery country could not be recognised; confirm the buyer delivery country')
        elif not allowed:failed.append('Delivery location rule: '+reason.replace('Buyer country','Delivery country',1))
        else:destination_ok=True
    if req.get('delivery_date') and destination_ok and not any(('deadline' in f or 'lead time' in f) for f in failed):
        checks.append('Delivery country is an approved target market')
        checks.append('Door-to-door freight, customs and delivery cost and transit time are confirmed at quotation')
    if not req.get('delivery_date'):unknown.append('Required delivery date is unspecified')
    if not req.get('delivery_location'):unknown.append('Buyer delivery location is unspecified')
    comparable=False;unit_price=None
    if offer.get('price') is not None and offer.get('currency') and offer.get('price_unit'):
        try:
            factor,base=quantity(1,offer['price_unit'])
            comparable=base==req['unit'];unit_price=number(offer['price'])/factor if comparable else None
        except ValueError:pass
    price_comparison='Unknown or incompatible price basis; no price comparison made'
    if comparable:
        price_comparison='Internal '+str(unit_price)+' '+offer['currency']+' per '+req['unit']+'; no margin, freight or FX applied'
        if req.get('budget') is not None:
            if req.get('currency')!=offer['currency']:unknown.append('Budget currency differs; no approved timestamped FX supplied')
            elif unit_price*needed>number(req['budget']):failed.append('Total source price exceeds explicit budget (freight excluded)')
    elif req.get('budget') is not None:unknown.append('Budget cannot be checked against unknown price basis')
    if failed:status='Incompatible'
    elif unknown:status='Requires Stock Reconfirmation' if any('stock' in s.lower() for s in unknown) else 'Requires Clarification'
    elif available<needed:status='Partial Quantity'
    else:status='Within Explicit Tolerance' if tolerated else 'Exact Compatible'
    coverage=min(Decimal(1),available/needed) if available is not None and req['unit']==unit else Decimal(0)
    factors=[]
    if status in COMPATIBLE:
        factors=[{'reason':'All hard technical constraints satisfied','points':config.specification_weight},{'reason':'Verified quantity coverage','points':str(Decimal(config.coverage_weight)*coverage)},{'reason':'Fresh approved stock evidence','points':config.freshness_weight}]
        if lead is not None:factors.append({'reason':'Known dispatch lead time','points':str(Decimal(config.lead_weight)/(1+number(lead)))})
        if req.get('delivery_location') and str(offer.get('location') or '').casefold()==req['delivery_location'].casefold():factors.append({'reason':'Same stated location; delivery still subject to review','points':config.location_weight})
    return {'offer':offer,'status':status,'failed_constraints':list(dict.fromkeys(failed)),'uncertain_fields':list(dict.fromkeys(unknown)),'checks':checks,'score':str(min(Decimal(100),sum((number(f['points']) for f in factors),Decimal(0)))),'ranking_reasons':factors,'rule_version':config.rule_version,'coverage':str(coverage),'quantity':str(available) if available is not None else None,'moq':str(moq) if moq is not None else None,'unit':req['unit'],'unit_price':str(unit_price) if unit_price is not None else None,'price_comparable':comparable,'price_comparison':price_comparison,'retrieval_similarity':terminology(req['product'],offer['product']),'explanation':checks+failed+unknown,'recommended_actions':['Confirm '+u for u in unknown]}

def rank(candidates,config):
    groups={}
    for c in candidates:
        if c['status'] in COMPATIBLE and c['unit_price'] is not None:groups.setdefault((c['offer']['currency'],c['unit']),[]).append(c)
    for items in groups.values():
        low=min(number(c['unit_price']) for c in items)
        for c in items:
            points=Decimal(config.price_weight)*(low/number(c['unit_price'])) if number(c['unit_price'])>0 else Decimal(0)
            c['ranking_reasons'].append({'reason':'Relative price within same currency and normalized unit only','points':str(points)})
            c['score']=str(min(Decimal(100),number(c['score'])+points))
    return sorted(candidates,key=lambda c:(c['status'] not in COMPATIBLE,-number(c['score']),-Decimal(str(c['retrieval_similarity']))))

def allocate(req,candidates):
    if not candidates:raise ValueError('Select candidates')
    if len({c['offer']['catalog_id'] for c in candidates})!=len(candidates):raise ValueError('The same stock cannot be allocated twice in a proposal')
    if any(c['status'] not in COMPATIBLE for c in candidates):raise ValueError('Only verified compatible candidates can enter a sourcing proposal')
    if len(candidates)>1:
        if any(c['unit_price'] is None or not c['offer'].get('currency') for c in candidates):raise ValueError('Multi-offer sourcing requires verified comparable price bases')
        if len({(c['offer']['currency'],c['unit']) for c in candidates})!=1:raise ValueError('Multi-offer currencies or price units differ')
        if len({(material_key(c['offer']['material']),str(c['offer'].get('grade') or '').casefold(),str(c['offer'].get('gsm')),tuple(c['offer'].get('dimensions_mm') or [])) for c in candidates})!=1:raise ValueError('Multi-offer sourcing cannot mix differing grades or specifications')
    remaining=number(req['quantity']);allocation=[]
    for i,c in enumerate(candidates):
        if remaining<=0:break
        qty=min(number(c['quantity']),remaining)
        # Leave enough for the MOQ of the next supplier when a split is necessary.
        if i+1<len(candidates) and remaining>number(c['quantity']):
            next_moq=number(candidates[i+1]['moq'] or 0)
            if remaining-qty<next_moq:qty=remaining-next_moq
        if qty<number(c['moq'] or 0):raise ValueError('Allocation does not satisfy supplier MOQ')
        if c['unit'] in ('pcs','sheets'):qty=qty.to_integral_value(rounding=ROUND_FLOOR)
        allocation.append(Allocation(candidate_id=c['id'],quantity=str(qty)));remaining-=qty
    filled=number(req['quantity'])-remaining
    return Plan(allocations=allocation,quantity=str(filled),unit=req['unit'],coverage=str(filled/number(req['quantity'])),complete=remaining==0,explanation='Internal proposal only. No inventory is reserved. Other proposals may reference the same stock; availability must be revalidated before any commercial commitment.')
