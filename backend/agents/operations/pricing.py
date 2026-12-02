"""Deterministic quote checks against current, verified inventory."""
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from agents.buyer_matching.normalization import quantity


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class PricingPolicy(StrictModel):
    minimum_margin: Decimal = Field(ge=0, lt=100, max_digits=7, decimal_places=4)
    low_margin: Literal['Block', 'Needs Review', 'Warning']
    reason: str = Field(min_length=8, max_length=500)


def band_findings(margin, policy):
    """Owner band (D-009): gross margin must be 7-12% after door-to-door costs. Outside the band always blocks. Inside
    it, the Operations minimum can still raise the floor, with its configured outcome."""
    from core.profit_policy import DEFAULT_BAND, effective_minimum
    low, high = DEFAULT_BAND
    if margin < low:
        return [('BELOW_OWNER_MARGIN_BAND', 'Block')]
    if margin > high:
        return [('ABOVE_OWNER_MARGIN_BAND', 'Block')]
    if policy:
        minimum, warning = effective_minimum(policy.minimum_margin)
        if warning:
            return [('PRICING_POLICY_OUTSIDE_OWNER_BAND', 'Needs Review')]
        if margin < minimum:
            return [('BELOW_MINIMUM_MARGIN', policy.low_margin)]
    return []


class Charge(StrictModel):
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=6)
    evidence: str = Field(min_length=3, max_length=500)


class ExchangeRate(StrictModel):
    source_currency: str = Field(pattern=r'^[A-Z]{3}$')
    rate: Decimal = Field(gt=0, max_digits=18, decimal_places=10)
    source: str = Field(min_length=3, max_length=500)
    observed_at: datetime


class Quote(StrictModel):
    catalog_id: int = Field(gt=0)
    shortlist_id: Optional[int] = Field(default=None, gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    unit: str = Field(min_length=1, max_length=20)
    selling_price: Optional[Decimal] = Field(default=None, max_digits=18, decimal_places=6)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    valid_until: datetime
    freight: Optional[Charge] = None
    charges: list[Charge] = Field(default_factory=list, max_length=20)
    exchange_rate: Optional[ExchangeRate] = None


class MultiQuote(StrictModel):
    shortlist_id: int = Field(gt=0)
    allocations: list[Quote] = Field(min_length=2, max_length=30)


def evaluate(quote, offer, policy, at, *, apply_margin=True):
    findings = []
    cost = None
    result = {}
    if policy is None:
        findings.append(('POLICY_REQUIRED', 'Block'))
    if quote.valid_until.tzinfo is None or quote.valid_until <= at:
        findings.append(('QUOTE_EXPIRED_OR_INVALID', 'Block'))
    if quote.selling_price is None or quote.selling_price <= 0:
        findings.append(('SELLING_PRICE_REQUIRED', 'Block'))
    if quote.freight is None:
        findings.append(('LOGISTICS_COST_REQUIRED', 'Block'))
    if not offer or not offer['verified']:
        findings.append(('UNVERIFIED_INVENTORY', 'Block'))
    else:
        try:
            ordered, unit = quantity(quote.quantity, quote.unit)
            available, stock_unit = quantity(offer['quantity'], offer['unit'])
            minimum, minimum_unit = quantity(offer['moq'], offer.get('moq_unit') or offer['unit'])
            if unit != stock_unit or unit != minimum_unit:
                raise ValueError('Incompatible stock and order units')
            if not minimum <= ordered <= available:
                findings.append(('QUANTITY_OUTSIDE_STOCK_OR_MOQ', 'Block'))
            if offer['price'] is None or not offer['currency']:
                findings.append(('FRESH_SUPPLIER_PRICE_REQUIRED', 'Block'))
            else:
                basis, price_unit = quantity(1, offer['price_unit'])
                if price_unit != unit:
                    raise ValueError('Incompatible price basis')
                converted = Decimal(offer['price']) * ordered / basis
                if not converted.is_finite() or converted < 0:
                    findings.append(('INVALID_SUPPLIER_PRICE', 'Block'))
                elif quote.currency == offer['currency']:
                    cost = converted
                else:
                    fx = quote.exchange_rate
                    if fx is None or fx.source_currency != offer['currency'] or fx.observed_at.tzinfo is None or fx.observed_at > at:
                        findings.append(('VERIFIED_EXCHANGE_RATE_REQUIRED', 'Block'))
                    else:
                        cost = converted * fx.rate

            if cost is not None and quote.freight is not None and quote.selling_price is not None and quote.selling_price > 0:
                landed = cost + quote.freight.amount + sum((charge.amount for charge in quote.charges), Decimal(0))
                revenue = quote.selling_price * quote.quantity
                profit = revenue - landed
                margin = profit / revenue * 100
                result = {
                    'supplier_cost': str(cost), 'landed_cost': str(landed),
                    'unit_landed_cost': str(landed / quote.quantity),
                    'revenue': str(revenue), 'gross_profit': str(profit),
                    'gross_margin_pct': str(margin),
                    'markup_pct': str(profit / landed * 100) if landed else None,
                }
                if apply_margin:
                    findings.extend(band_findings(margin, policy))
        except (ValueError, ArithmeticError):
            findings.append(('INVALID_STOCK_QUANTITY_OR_PRICE_BASIS', 'Block'))

    priority = {'Allow':0, 'Warning':1, 'Needs Review':2, 'Block':3}
    return {
        'decision': max((outcome for _, outcome in findings), default='Allow', key=priority.get),
        'findings': [{'code':code, 'outcome':outcome} for code, outcome in findings],
        'calculation': result,
    }


def consolidate(lines, policy):
    findings = [
        {**finding, 'catalog_id': catalog_id}
        for catalog_id, result in lines for finding in result['findings']
    ]
    calculation = {}
    if not any(finding['outcome'] == 'Block' for finding in findings):
        totals = {key: sum((Decimal(result['calculation'][key]) for _, result in lines), Decimal(0))
                  for key in ('supplier_cost', 'landed_cost', 'revenue')}
        profit = totals['revenue'] - totals['landed_cost']
        margin = profit / totals['revenue'] * 100
        calculation = {**{key: str(value) for key, value in totals.items()},
                       'gross_profit': str(profit), 'gross_margin_pct': str(margin),
                       'markup_pct': str(profit / totals['landed_cost'] * 100) if totals['landed_cost'] else None}
        findings.extend({'code': code, 'outcome': outcome} for code, outcome in band_findings(margin, policy))
    priority = {'Allow': 0, 'Warning': 1, 'Needs Review': 2, 'Block': 3}
    return {'decision': max((f['outcome'] for f in findings), default='Allow', key=priority.get),
            'findings': findings, 'calculation': calculation,
            'allocations': [{'catalog_id': catalog_id, **result} for catalog_id, result in lines]}
