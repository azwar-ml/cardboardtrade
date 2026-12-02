"""Shipment and export quotation calculations using source-specific terms."""
from datetime import date
from decimal import Decimal, ROUND_UP, ROUND_HALF_UP, localcontext, Context
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_serializer, model_validator

Positive = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=6)]
Money = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=6)]
Currency = Literal['USD', 'PKR']
# The allowed band is checked in api.py against the owner's policy (core/profit_policy.py), 7 to 12 while unset.
Margin = Annotated[Decimal, Field(gt=0, lt=100, decimal_places=2)]
TradeTerm = Literal['EXW', 'FCA', 'FOB', 'CFR', 'CIF', 'CPT', 'CIP', 'DAP', 'DPU', 'DDP']


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


Description = Annotated[str, Field(min_length=1, max_length=1000)]


class Shipment(Record):
    origin_country: Literal['Pakistan'] = 'Pakistan'
    origin: Description
    destination_country: Description
    destination: Description
    delivery_location: Description
    named_place: Description
    product: Description
    quantity: int = Field(gt=0, le=100000000)
    cartons: int = Field(gt=0, le=100000000)
    length_cm: Positive
    width_cm: Positive
    height_cm: Positive
    gross_kg: Positive
    net_kg: Optional[Positive] = None
    shipment_date: date
    mode: Literal['sea_lcl', 'sea_fcl', 'air', 'express', 'inland']
    container_type: Optional[Description] = None
    containers: Optional[int] = Field(None, gt=0, le=100000)
    incoterm: TradeTerm

    @model_validator(mode='after')
    def validate_shipment(self):
        if self.net_kg is not None and self.net_kg > self.gross_kg:
            raise ValueError('Net weight exceeds gross weight')
        if self.mode == 'sea_fcl' and not (self.container_type and self.containers):
            raise ValueError('FCL requires a container type and count')
        if self.incoterm in {'FOB', 'CFR', 'CIF'} and self.mode not in {'sea_lcl', 'sea_fcl'}:
            raise ValueError('Select a sea shipment for FOB, CFR or CIF')
        return self

    @property
    def cbm(self):
        return self.length_cm * self.width_cm * self.height_cm * self.cartons / 1000000


class Provider(Record):
    legal_name: Description
    website: HttpUrl
    services: list[Description] = Field(min_length=1, max_length=20)
    routes: list[Description] = Field(min_length=1, max_length=50)
    evidence: Description
    quotation_method: Description


class Charge(Record):
    key: Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]{0,59}$')]
    description: Description
    category: Literal['customization', 'origin_transport', 'origin_handling',
                      'export_clearance', 'freight', 'insurance', 'destination_handling',
                      'import_clearance', 'duties_taxes', 'delivery', 'operations']
    payer: Literal['seller', 'buyer']
    amount: Money
    # Optional. When missing the charge is in the draft currency (the old behaviour).
    currency: Optional[Currency] = None

    @model_serializer(mode='wrap')
    def omit_empty_currency(self, handler):
        # Keep the stored form of old charges identical, so record fingerprints do not change.
        data = handler(self)
        if data.get('currency') is None:
            data.pop('currency', None)
        return data


class FreightQuote(Record):
    provider_id: int = Field(gt=0)
    shipment: Shipment
    basis: Literal['cbm', 'weight_measure', 'container', 'actual_kg',
                   'chargeable_kg', 'metric_ton', 'route']
    rate: Money
    volumetric_divisor: Optional[Positive] = None
    minimum_billable_units: Money = Decimal(0)
    currency: Currency
    source_kind: Literal['estimated', 'published', 'provider_quoted',
                         'approved_integration', 'official_api']
    source: Description
    quoted_at: date
    valid_until: date
    freight_payer: Literal['seller', 'buyer']
    charges: list[Charge] = Field(default_factory=list, max_length=50)

    @model_validator(mode='after')
    def validate_rate(self):
        allowed = {'sea_lcl': {'cbm', 'weight_measure', 'metric_ton', 'route'},
                   'sea_fcl': {'container', 'route'},
                   'air': {'chargeable_kg', 'actual_kg', 'route'},
                   'express': {'chargeable_kg', 'route'}, 'inland': {'route'}}
        if self.basis not in allowed[self.shipment.mode]:
            raise ValueError('Pricing basis does not match shipment mode')
        if self.basis == 'chargeable_kg' and self.volumetric_divisor is None:
            raise ValueError('Enter the provider volumetric divisor in cm³/kg')
        if not self.quoted_at <= self.valid_until or self.quoted_at > date.today():
            raise ValueError('Invalid quotation dates')
        for charge in self.charges:
            check_payer(self.shipment.incoterm, charge.category, charge.payer)
            if charge.currency not in (None, self.currency):
                raise ValueError('A charge inside a freight quote must use the freight quote currency')
        check_payer(self.shipment.incoterm, 'freight', self.freight_payer)
        if any(c.category == 'freight' or c.key == 'base_freight' for c in self.charges):
            raise ValueError('Base freight is already entered as the rate')
        unique_keys(self.charges)
        return self


def unique_keys(charges):
    if len({charge.key for charge in charges}) != len(charges):
        raise ValueError('Each cost item requires a unique key')


def check_payer(term, category, payer):
    # Named-place handling and optional insurance can depend on the contract.
    if category == 'export_clearance':
        expected = 'buyer' if term == 'EXW' else 'seller'
    elif category in {'import_clearance', 'duties_taxes'}:
        expected = 'seller' if term == 'DDP' else 'buyer'
    elif category == 'freight':
        expected = 'buyer' if term in {'EXW', 'FCA', 'FOB'} else 'seller'
    elif category == 'insurance' and term in {'CIF', 'CIP'}:
        expected = 'seller'
    else:
        return
    if payer != expected:
        raise ValueError(f'{term} assigns {category} to the {expected}')


def freight_amounts(quote):
    with localcontext(Context(prec=80)):
        shipment = quote.shipment
        tons = shipment.gross_kg / 1000
        units = {'cbm': shipment.cbm, 'weight_measure': max(shipment.cbm, tons),
                 'container': Decimal(shipment.containers or 0), 'actual_kg': shipment.gross_kg,
                 'metric_ton': tons, 'route': Decimal(1)}
        if quote.basis == 'chargeable_kg':
            units['chargeable_kg'] = max(shipment.gross_kg, shipment.cbm * 1000000 / quote.volumetric_divisor)
        billable = max(units[quote.basis], quote.minimum_billable_units)
        base = billable * quote.rate
        total = base + sum(c.amount for c in quote.charges)
        seller = (base if quote.freight_payer == 'seller' else Decimal(0)) + sum(
            c.amount for c in quote.charges if c.payer == 'seller'
        )
        return {'billable_units': billable, 'cbm': shipment.cbm, 'base': base,
                'total': total, 'seller': seller, 'buyer': total - seller,
                'per_kg': rounded(total / shipment.gross_kg),
                'per_ton': rounded(total / tons), 'per_cbm': rounded(total / shipment.cbm),
                'per_container': rounded(total / shipment.containers) if shipment.containers else None}


class SupplierQuote(Record):
    supplier: Description
    source: Description
    currency: Currency
    unit_price: Positive
    moq: int = Field(gt=0)
    valid_until: date
    included_charge_keys: list[Description] = Field(default_factory=list, max_length=50)


class FX(Record):
    usd_to_pkr: Positive
    source: Description
    observed_on: date
    valid_until: date

    @model_validator(mode='after')
    def dates(self):
        if self.observed_on > min(date.today(), self.valid_until):
            raise ValueError('Invalid exchange-rate dates')
        return self


class SalesDraft(Record):
    shortlist_id: int = Field(gt=0)
    freight_id: int = Field(gt=0)
    supplier: SupplierQuote
    currency: Currency
    margin: Margin = Decimal(10)
    # None = use the owner's pricing method, or gross margin while the owner has not decided (OQ-047).
    method: Optional[Literal['gross_margin', 'markup']] = None
    fx: Optional[FX] = None
    additional_charges: list[Charge] = Field(default_factory=list, max_length=50)
    missing_costs: list[Description] = Field(default_factory=list, max_length=50)


def rounded(amount, rounding=ROUND_HALF_UP):
    return amount.quantize(Decimal('0.01'), rounding=rounding)


def calculate(draft, quote):
    with localcontext(Context(prec=80)):
        quantity = quote.shipment.quantity
        if quantity < draft.supplier.moq:
            raise ValueError('Shipment quantity is below the supplier MOQ')
        unique_keys([*quote.charges, *draft.additional_charges])
        covered = {'base_freight', *(c.key for c in quote.charges)}
        if covered.intersection(draft.supplier.included_charge_keys) or any(
            c.key in covered or c.key in draft.supplier.included_charge_keys or c.category == 'freight'
            for c in draft.additional_charges
        ):
            raise ValueError('A charge is already included in the supplier or freight quote')
        for charge in draft.additional_charges:
            check_payer(quote.shipment.incoterm, charge.category, charge.payer)

        def convert(amount, currency):
            if currency == draft.currency:
                return amount
            if draft.fx is None:
                raise ValueError('An exchange rate and source are required for mixed currencies')
            return amount * draft.fx.usd_to_pkr if currency == 'USD' else amount / draft.fx.usd_to_pkr

        freight = freight_amounts(quote)
        product = rounded(convert(draft.supplier.unit_price * quantity, draft.supplier.currency))
        seller_freight = rounded(convert(freight['seller'], quote.currency))
        additional = rounded(sum((convert(c.amount, c.currency or draft.currency)
                                  for c in draft.additional_charges if c.payer == 'seller'), Decimal(0)))
        cost = product + seller_freight + additional
        margin = draft.margin / 100
        selling = cost * (1 + margin) if draft.method == 'markup' else cost / (1 - margin)
        selling = rounded(selling, ROUND_UP)
        return {'product_subtotal': product, 'seller_freight': seller_freight, 'additional': additional,
                'total_seller_cost': cost, 'gross_profit': selling - cost, 'selling_price': selling,
                'price_per_unit': (selling / quantity).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP),
                'freight': freight}
