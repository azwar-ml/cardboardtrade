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

def normalize(req):
    d=req.model_dump(mode='json');q,u=quantity(req.quantity,req.unit)
    d.update(quantity=str(q),unit=u,material=material(req.material),grade=req.grade.strip().casefold() if req.grade else None,dimensions_mm=[str(n) for n in dimensions(req.dimensions)] if req.dimensions else None)
    if req.delivery_date:
        try:d['delivery_date']=dt.date.fromisoformat(req.delivery_date).isoformat()
        except ValueError:raise ValueError('Delivery date must be an explicit ISO calendar date')
    return d

def terminology(a,b):return round(token_set_ratio(a or '',b or ''),2)
