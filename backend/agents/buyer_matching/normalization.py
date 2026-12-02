"""Exact unit arithmetic only. No estimated weights, prices or FX."""
import re,datetime as dt
from decimal import Decimal,InvalidOperation
from rapidfuzz.fuzz import token_set_ratio

MATERIALS={'corrugated cardboard':'corrugated','corrugated board':'corrugated','corrugated':'corrugated','cardboard':'cardboard','kraft paper':'kraft','kraft':'kraft','duplex paperboard':'duplex','duplex board':'duplex','duplex':'duplex','paperboard':'paperboard','linerboard':'linerboard'}
UNITS={'kg':('kg',Decimal(1)),'kilograms':('kg',Decimal(1)),'ton':('kg',Decimal(1000)),'tons':('kg',Decimal(1000)),'tonne':('kg',Decimal(1000)),'tonnes':('kg',Decimal(1000)),'metric tons':('kg',Decimal(1000)),'mt':('kg',Decimal(1000)),'pcs':('pcs',Decimal(1)),'piece':('pcs',Decimal(1)),'pieces':('pcs',Decimal(1)),'boxes':('pcs',Decimal(1)),'sheets':('sheets',Decimal(1)),'sheet':('sheets',Decimal(1))}

def number(value):
    try:
        n=Decimal(str(value))
        if not n.is_finite() or n<0:raise ValueError('Number must be finite and non-negative')
        return n
    except (InvalidOperation,TypeError):raise ValueError('Invalid numeric value')

def quantity(value,unit):
    key=str(unit or '').strip().lower()
    if key not in UNITS:raise ValueError('Unsupported quantity unit: '+key)
    base,factor=UNITS[key];n=number(value)*factor
    if base in ('pcs','sheets') and n!=n.to_integral_value():raise ValueError('Pieces and sheets must be whole units')
    return n,base

def dimensions(value):
    if value in (None,''):return None
    match=re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)(?:\s*[x×]\s*(\d+(?:\.\d+)?))?\s*(mm|cm|in|inch|inches)\s*',str(value),re.I)
    if not match:raise ValueError('Dimensions require two or three values with explicit mm, cm or inches')
    factor={'mm':Decimal(1),'cm':Decimal(10),'in':Decimal('25.4'),'inch':Decimal('25.4'),'inches':Decimal('25.4')}[match[4].lower()]
    out=[number(x)*factor for x in match.groups()[:3] if x is not None]
    if any(n<=0 for n in out):raise ValueError('Dimensions must be positive')
    return out

def material(value):
    text=re.sub(r'\s+',' ',str(value or '').strip().lower())
    return MATERIALS.get(text,text) or None

_CODE=re.compile(r'(wt|w|k|t|m|f|cm|c)\s*\d{2,4}')
_LINER_FAMILY={'k':'kraft','t':'test','w':'white top','wt':'white top'}

def material_profile(value):
    """Deterministic material family of one side: (specific liner families, structure, recognised).
    Board-build codes: K=kraft liner, T=test liner, W/WT=white top, M/F/C/CM=medium/fluting (no liner family)."""
    text=re.sub(r'\s+',' ',str(value or '').strip().lower())
    if not text:return frozenset(),None,False
    parts=[p.strip() for p in re.split(r'[/+]',text) if p.strip()]
    if parts and all(_CODE.fullmatch(p) for p in parts):
        fam={_LINER_FAMILY[m.group(1)] for p in parts for m in [_CODE.fullmatch(p)] if m.group(1) in _LINER_FAMILY}
        return frozenset(fam),('corrugated' if len(parts)>1 else None),True
    fam=set();structure=None;known=False
    if re.search(r'white[\s-]?top|white\s+(kraft|liner)',text):fam.add('white top');text=re.sub(r'white[\s-]?top|white\s+(kraft|liner)',' ',text)
    if re.search(r'test[\s-]?liner',text):fam.add('test')
    if re.search(r'kraft',text):fam.add('kraft')
    if re.search(r'duplex',text):fam.add('duplex');structure='solid'
    if re.search(r'\bcorrugated\b|\bflut',text):structure='corrugated' if structure is None else structure
    if re.search(r'recycled|cardboard|paperboard|linerboard|board|paper',text):known=True
    return frozenset(fam),structure,bool(fam or structure or known)

def material_match(wanted,actual):
    """'compatible', 'conflict' or 'unknown'. A conflict is returned only when families clearly disagree."""
    wf,ws,wk=material_profile(wanted);af,as_,ak=material_profile(actual)
    if not wk or not ak:
        w=re.sub(r'\s+',' ',str(wanted or '').strip().lower());a=re.sub(r'\s+',' ',str(actual or '').strip().lower())
        return 'compatible' if w and w==a else 'unknown'
    if ws and as_ and ws!=as_:return 'conflict'
    if wf and af:return 'compatible' if wf&af else 'conflict'
    if not wf:return 'compatible' if (not ws or as_) else 'unknown'  # buyer names no liner family; the offer must at least show the same structure
    return 'unknown'  # buyer wants a specific family but the offer does not say which

def material_key(value):
    fam,structure,known=material_profile(value)
    return (tuple(sorted(fam)),structure) if known else material(value)

def normalize(req):
    d=req.model_dump(mode='json');q,u=quantity(req.quantity,req.unit)
    d.update(quantity=str(q),unit=u,material=material(req.material),grade=req.grade.strip().casefold() if req.grade else None,dimensions_mm=[str(n) for n in dimensions(req.dimensions)] if req.dimensions else None)
    if req.delivery_date:
        try:d['delivery_date']=dt.date.fromisoformat(req.delivery_date).isoformat()
        except ValueError:raise ValueError('Delivery date must be an explicit ISO calendar date')
    return d

def terminology(a,b):return round(token_set_ratio(a or '',b or ''),2)
