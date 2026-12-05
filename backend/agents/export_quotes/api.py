"""Internal freight and sales quotation review. No outbound side effects."""
import json
import re
import unicodedata
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from agents.buyer_intent.api import admin
from agents.buyer_rfq.extraction import MAX_FILE_BYTES, validate_attachment
from core.db import database_path
from agents.buyer_matching.api import shortlist_data, candidates
from agents.buyer_matching.normalization import number
from agents.buyer_matching.service import shared_inventory
from agents.buyer_matching.storage import connection, digest, now
from agents.operations.api import enforce_action, policy
from agents.operations import product_margins, quote_pilot
from agents.supplier_discovery.api import admin as pilot_admin
from agents.buyer_discovery.geography import buyer_market, destination_block
from core import profit_policy
from .pricing import (
    Description, FreightQuote, Provider, Record, SalesDraft, Shipment, calculate, freight_amounts,
)

router = APIRouter(prefix='/api/v1/export-quotes', dependencies=[Depends(admin)])
Kind = Literal['provider', 'request', 'freight', 'sales']


class Decision(Record):
    action: Literal['approve', 'verify', 'reject']
    reason: Description


def check_schema(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='export_records'").fetchone():
        raise HTTPException(503, 'Export quotations require the verified-backup migration')


def get(db, kind, identifier):
    row = db.execute('SELECT * FROM export_records WHERE kind=? AND id=?', (kind, identifier)).fetchone()
    if row is None:
        raise HTTPException(404, f'{kind.title()} record not found')
    return row


def audit(db, identifier, actor, action, reason):
    db.execute('INSERT INTO export_audit(record_id,actor_id,action,reason,created_at) VALUES(?,?,?,?,?)',
               (identifier, actor, action, reason, now()))


def put(db, kind, payload, actor):
    fingerprint = digest(payload)
    result = db.execute(
        """INSERT INTO export_records(kind,payload,fingerprint,status,actor_id,created_at)
           VALUES(?,?,?,'Pending review',?,?) ON CONFLICT(kind,fingerprint) DO NOTHING""",
        (kind, json.dumps(payload), fingerprint, actor, now()),
    )
    row = db.execute('SELECT * FROM export_records WHERE kind=? AND fingerprint=?', (kind, fingerprint)).fetchone()
    if result.rowcount:
        audit(db, row['id'], actor, 'Created', 'Submitted for internal review')
    return row


def freight_status(db, row, payload):
    if row['status'] == 'Rejected':
        return 'Rejected'
    if date.fromisoformat(payload['valid_until']) < date.today():
        return 'Expired'
    if row['status'] == 'Verified':
        provider = get(db, 'provider', payload['provider_id'])
        return 'Verified current' if provider['status'] == 'Approved' else 'QUOTE_REQUIRED'
    return payload['source_kind']


def delivery_point(location):
    """Return the address/locality and explicit country suffix, allowing country aliases."""
    parts = re.split(r'[,\s]+', unicodedata.normalize('NFKC', location or '').casefold().strip(' ,'))
    for index in range(len(parts)):
        _, _, country = buyer_market(' '.join(parts[index:]))
        if country:
            return tuple(parts[:index]), country
    return tuple(parts), None


def verify_destination(reviewed_location, shipment):
    point, country = delivery_point(reviewed_location)
    if not any(point) or country is None:
        raise HTTPException(409, 'The approved buyer requirement must specify a delivery point and country')
    _, _, shipment_country = buyer_market(shipment.destination_country)
    freight_point, freight_country = delivery_point(shipment.delivery_location)
    if shipment_country != country or (freight_country and freight_country != country) or freight_point != point:
        raise HTTPException(409, 'Freight delivery point and country must match the approved buyer requirement')
    if shipment.incoterm in DOOR_TO_DOOR_TERMS:
        named_point, named_country = delivery_point(shipment.named_place)
        if named_point != point or (named_country and named_country != country):
            raise HTTPException(409, 'Incoterm named place must match the approved buyer delivery point and country')


def product_name(value):
    return ' '.join(unicodedata.normalize('NFKC', value or '').casefold().split())


def verify_supplier_price(candidate, supplier):
    currency = candidate['offer'].get('currency')
    missing = 'Each approved allocation needs a verified supplier price per piece and currency'
    if not candidate.get('price_comparable') or candidate.get('unit') != 'pcs' or not currency:
        raise HTTPException(409, missing)
    try:
        price = number(candidate.get('unit_price'))
    except ValueError as exc:
        raise HTTPException(409, missing) from exc
    if price <= 0:
        raise HTTPException(409, missing)
    if (price, currency) != (supplier.unit_price, supplier.currency):
        raise HTTPException(409, 'Supplier unit price and currency must match the approved shortlist. '
                            'Review the updated supplier price and approve a new shortlist for changed terms.')


def valid_shortlist(db, draft, shipment, actor):
    row = db.execute('SELECT * FROM buyer_match_shortlists WHERE id=?', (draft.shortlist_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'Supplier shortlist not found')
    data = shortlist_data(db, row, actor)
    plan = data['payload']
    if data['status'] != 'Approved' or data['stale'] or not plan['complete']:
        raise HTTPException(409, 'An approved, current and complete supplier shortlist is required')
    verify_destination(data['delivery_location'], shipment)
    if plan['unit'] != 'pcs' or Decimal(plan['quantity']) != shipment.quantity:
        raise HTTPException(409, 'Shipment quantity must match the approved shortlist in pieces')
    ids = {a['candidate_id'] for a in plan['allocations']}
    selected = {item['id']: item for item in candidates(db, row['job_id']) if item['id'] in ids}
    if not ids or selected.keys() != ids:
        raise HTTPException(409, 'All approved supplier shortlist allocations must be available')
    offers = [item['offer'] for item in selected.values()]
    names = {str(offer.get('supplier', '')).strip().casefold() for offer in offers}
    if len({offer.get('vendor_id') for offer in offers}) != 1 or names != {draft.supplier.supplier.casefold()}:
        raise HTTPException(409, 'Enter a confirmed quotation from the single supplier on the approved shortlist')
    if {product_name(offer.get('product')) for offer in offers} != {product_name(shipment.product)}:
        raise HTTPException(409, 'Freight product must match the product on every approved shortlist allocation')
    for item in selected.values():
        verify_supplier_price(item, draft.supplier)
    return row['version']


# Cost lines an Incoterm needs before a quote can be approved: term -> (Charge category, blocker text).
# Owner decision D-010 (2026-12-02): we sell door-to-door. An approvable quote needs a delivered term, and the
# destination legs must come from the admin-verified logistics quote, never from a manual draft line.
DOOR_TO_DOOR_TERMS = ('DAP', 'DPU', 'DDP')
DOOR_TO_DOOR_LEGS = {
    'DAP': (('delivery', 'final delivery to the buyer'),),
    'DPU': (('delivery', 'final delivery to the buyer'),),
    'DDP': (('delivery', 'final delivery to the buyer'), ('import_clearance', 'destination customs clearance'),
            ('duties_taxes', 'import duties and taxes')),
}


def door_to_door_blockers(freight, draft_lines):
    term = freight['shipment']['incoterm']
    if term not in DOOR_TO_DOOR_TERMS:
        return [f'Door-to-door delivery is required: use a delivered term (DAP, DPU or DDP), not {term}']
    verified = {line['category'] for line in freight.get('charges', []) if line.get('payer') == 'seller'}
    manual = {line['category'] for line in draft_lines}
    out = []
    for category, label in DOOR_TO_DOOR_LEGS[term]:
        if category in verified:
            continue
        out.append(f'The verified logistics quote must include {label}' +
                   (' (a manual line in the draft is not verified evidence)' if category in manual else ''))
    return out


REQUIRED_COST_LINES = {
    'CIF': ('insurance', 'Insurance charge is required for CIF'),
    'CIP': ('insurance', 'Insurance charge is required for CIP'),
    'DDP': ('duties_taxes', 'Duties and import tax charge is required for DDP'),
}


def approval_margin(db, draft):
    pricing = policy(db, 'pricing')
    pilot = quote_pilot.enabled()
    if pilot:
        default, warning = quote_pilot.default_margin()
    elif pricing:
        default, warning = profit_policy.effective_minimum(pricing['payload'].get('minimum_margin'))
    else:
        default, warning = profit_policy.DEFAULT_BAND[0], 'A current Operations pricing policy is required'
    configured = product_margins.minimums(db)
    floors = {}
    if configured:
        shortlist = db.execute('SELECT job_id,payload FROM buyer_match_shortlists WHERE id=?', (draft.shortlist_id,)).fetchone()
        if shortlist:
            allocations = json.loads(shortlist['payload'])['allocations']
            selected = {line['candidate_id'] for line in allocations}
            for item in candidates(db, shortlist['job_id']):
                if item['id'] in selected:
                    catalog_id = item['offer']['catalog_id']
                    floors[catalog_id] = configured.get(catalog_id, default)
    minimum = max(floors.values(), default=default)
    checked = {'pricing_policy_id': pricing['id'] if pricing and not pilot else None,
               'minimum_margin': str(minimum)}
    if floors:
        checked['product_minimums'] = {str(key): str(value) for key, value in floors.items()}
    if pilot:
        checked['pilot'] = True
    return minimum, warning, checked


def sales_blockers(db, payload, actor, identifier=None, check_pilot_scope=True):
    draft = SalesDraft.model_validate(payload['draft'])
    row = get(db, 'freight', draft.freight_id)
    freight = json.loads(row['payload'])
    blockers = list(draft.missing_costs)
    market_block = destination_block(freight['shipment']['destination_country'])
    if market_block:
        blockers.append(market_block)
    if quote_pilot.enabled():
        if check_pilot_scope and (identifier is None or quote_pilot.quote_id(db) != identifier):
            blockers.append('Super Admin must designate this draft as the pilot quote')
        if not source_available(payload):
            blockers.append('Attach the original supplier quotation to this draft')
        if not source_available(freight):
            blockers.append('Attach the original written quote to the selected freight record')
    else:
        compliance = policy(db, 'compliance')
        if not compliance or compliance['payload'].get('quote_authorization') != 'Allow':
            blockers.append('Commercial quotation authorization is required in Operations')
    minimum, warning, _ = approval_margin(db, draft)
    cost = Decimal(payload['amounts']['total_seller_cost'])
    selling = Decimal(payload['amounts']['selling_price'])
    if warning:
        blockers.append(warning)
    elif not selling or draft.margin < minimum or (selling - cost) / selling * 100 < minimum:
        blockers.append(f'Quote does not meet the minimum gross margin of {minimum}%')
    state = profit_policy.read(db)
    low, high = state['band_in_use']
    if not low <= draft.margin <= high:
        blockers.append(f'Margin {draft.margin}% is outside the allowed band {low}-{high}%')
    if draft.method != state['method']:
        blockers.append(f"Quote method ({draft.method}) differs from the owner's pricing method ({state['method']})")
    if freight_status(db, row, freight) != 'Verified current':
        blockers.append('QUOTE_REQUIRED')
    shipment_date = date.fromisoformat(freight['shipment']['shipment_date'])
    if shipment_date < date.today():
        blockers.append('Shipment date has passed')
    if date.fromisoformat(freight['valid_until']) < shipment_date:
        blockers.append('Freight quote expires before shipment date')
    blockers.extend(door_to_door_blockers(freight, payload['draft'].get('additional_charges', [])))
    needed = REQUIRED_COST_LINES.get(freight['shipment']['incoterm'])
    if needed:
        lines = [*freight.get('charges', []), *payload['draft'].get('additional_charges', [])]
        if not any(line['category'] == needed[0] for line in lines):
            blockers.append(needed[1])
    if draft.supplier.valid_until < date.today():
        blockers.append('Supplier quotation expired')
    if draft.fx and draft.fx.valid_until < date.today():
        blockers.append('Exchange rate expired')
    try:
        version = valid_shortlist(db, draft, Shipment.model_validate(freight['shipment']), actor)
        if version != payload['shortlist_version']:
            blockers.append('Supplier shortlist changed')
    except HTTPException as exc:
        blockers.append(exc.detail)
    return blockers


def view(db, row, actor, history=False):
    result = dict(row)
    result['payload'] = payload = json.loads(row['payload'])
    if row['kind'] == 'freight':
        provider = get(db, 'provider', payload['provider_id'])
        result['provider_name'] = json.loads(provider['payload'])['legal_name']
        result['rate_status'] = freight_status(db, row, payload)
        result['comparison'] = {key: str(amount) if amount is not None else None
                                for key, amount in freight_amounts(FreightQuote.model_validate({k: v for k, v in payload.items() if k != 'source_file'})).items()}
    if row['kind'] == 'request':
        priorities = {'official_api': 0, 'approved_integration': 1, 'published': 1, 'provider_quoted': 2}
        matches = []
        for quote in db.execute("SELECT * FROM export_records WHERE kind='freight' AND status='Verified'"):
            value = json.loads(quote['payload'])
            if value['shipment'] == payload and freight_status(db, quote, value) == 'Verified current':
                matches.append((priorities[value['source_kind']], -quote['id']))
        result['verified_quote_ids'] = [-identifier for _, identifier in sorted(matches)]
        result['rate_status'] = 'Verified current' if matches else 'QUOTE_REQUIRED'
    if row['kind'] == 'sales':
        result['blockers'] = sales_blockers(db, payload, actor, row['id'])
        result['pilot_enabled'] = quote_pilot.enabled()
        result['pilot_quote_id'] = quote_pilot.quote_id(db) if result['pilot_enabled'] else None
        result['pilot_can_designate'] = (
            result['pilot_enabled'] and row['status'] == 'Pending review'
            and result['pilot_quote_id'] != row['id']
            and pilot_slot_available(db, result['pilot_quote_id'])
        )
        result['pricing_approved'] = row['status'] == 'Approved' and not result['blockers']
    if history:
        result['history'] = [dict(event) for event in db.execute(
            'SELECT * FROM export_audit WHERE record_id=? ORDER BY id', (row['id'],)
        )]
    return result


@router.get('/summary')
def summary():
    with connection() as db:
        check_schema(db)
        return {'status': 'Connected', 'profit_policy': profit_policy.public(profit_policy.read(db))}


@router.get('/records/{kind}')
def records(kind: Kind, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        rows = db.execute('SELECT * FROM export_records WHERE kind=? ORDER BY id DESC LIMIT 100', (kind,))
        # Read-only list: share one inventory read across all records (100 sales records: ~251 s -> ~3 s
        # on the 5,000-product benchmark, 2026-12-01). Results are identical; see buyer_matching shared_inventory().
        with shared_inventory():
            return {'items': [view(db, row, actor) for row in rows]}


@router.get('/records/{kind}/{identifier}')
def record(kind: Kind, identifier: int, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        return view(db, get(db, kind, identifier), actor, history=True)


@router.post('/providers')
def add_provider(provider: Provider, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        return view(db, put(db, 'provider', provider.model_dump(mode='json'), actor['id']), actor)


@router.post('/requests')
def add_request(shipment: Shipment, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        return view(db, put(db, 'request', shipment.model_dump(mode='json'), actor['id']), actor)


@router.post('/freight')
def add_freight(quote: FreightQuote, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        get(db, 'provider', quote.provider_id)
        return view(db, put(db, 'freight', quote.model_dump(mode='json'), actor['id']), actor)


@router.post('/sales')
def add_sales(draft: SalesDraft, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        db.execute('BEGIN IMMEDIATE')
        freight = json.loads(get(db, 'freight', draft.freight_id)['payload'])
        provider = json.loads(get(db, 'provider', freight['provider_id'])['payload'])
        quote = FreightQuote.model_validate({k: v for k, v in freight.items() if k != 'source_file'})
        market_block = destination_block(quote.shipment.destination_country)
        if market_block:
            raise HTTPException(422, market_block)
        state = profit_policy.read(db)
        low, high = state['band_in_use']
        if not low <= draft.margin <= high:
            raise HTTPException(422, f'Margin must be between {low} and {high} percent')
        if draft.method is None:
            draft = draft.model_copy(update={'method': state['method_in_use']})
        elif draft.method != state['method']:
            raise HTTPException(422, f"The owner's pricing method is {state['method']}")
        version = valid_shortlist(db, draft, quote.shipment, actor)
        try:
            amounts = calculate(draft, quote)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        payload = {'draft': draft.model_dump(mode='json'), 'shortlist_version': version,
                   'amounts': json.loads(json.dumps(amounts, default=str)), 'freight': freight,
                   'provider': provider['legal_name']}
        return view(db, put(db, 'sales', payload, actor['id']), actor)


@router.post('/records/{kind}/{identifier}/review')
def review(kind: Kind, identifier: int, decision: Decision, actor=Depends(admin)):
    with connection() as db:
        check_schema(db)
        db.execute('BEGIN IMMEDIATE')
        row = get(db, kind, identifier)
        payload = json.loads(row['payload'])
        allowed = {'provider': 'approve', 'freight': 'verify', 'sales': 'approve'}
        if decision.action not in ('reject', allowed.get(kind)):
            raise HTTPException(422, 'Review action is unavailable for this record')
        if decision.action == 'verify' and (
            freight_status(db, row, payload) in ('Expired', 'estimated', 'Rejected')
            or get(db, 'provider', payload['provider_id'])['status'] != 'Approved'
        ):
            raise HTTPException(409, 'Verification requires current source evidence and an approved provider')
        if kind == 'sales' and decision.action == 'approve':
            enforce_action(db, 'commercial_outbound', identifier, actor['id'], row['fingerprint'])
            blockers = sales_blockers(db, payload, actor, identifier)
            if blockers:
                raise HTTPException(409, {'blockers': blockers})
            # Traceability: keep which pricing policy and minimum margin this approval was checked against.
            _, _, checked = approval_margin(db, SalesDraft.model_validate(payload['draft']))
            db.execute('UPDATE export_records SET payload=? WHERE id=?', (json.dumps({**payload, 'approval': checked}), identifier))
            policy_label = 'pilot policy' if checked.get('pilot') else f"pricing policy {checked['pricing_policy_id']}"
            decision = Decision(action=decision.action, reason=(
                f"{decision.reason} [checked against {policy_label}, minimum margin {checked['minimum_margin']}%]")[:1000])
        status = {'approve': 'Approved', 'verify': 'Verified', 'reject': 'Rejected'}[decision.action]
        if row['status'] == 'Rejected' and status != 'Rejected':
            raise HTTPException(409, 'Submit a new record with corrected evidence')
        if row['status'] != status:
            db.execute('UPDATE export_records SET status=? WHERE id=?', (status, identifier))
            audit(db, identifier, actor['id'], status, decision.reason)
        return view(db, get(db, kind, identifier), actor, history=True)


def pilot_slot_available(db, selected):
    if selected is None:
        return True
    row = get(db, 'sales', selected)
    return row['status'] == 'Rejected' and not db.execute(
        "SELECT 1 FROM export_audit WHERE record_id=? AND action='Approved'", (selected,)
    ).fetchone()


@router.post('/pilot/{identifier}')
def select_pilot_quote(identifier: int, actor=Depends(pilot_admin)):
    if not quote_pilot.enabled():
        raise HTTPException(409, 'Pilot mode is disabled')
    _, warning = quote_pilot.default_margin()
    if warning:
        raise HTTPException(409, warning)
    with connection() as db:
        check_schema(db)
        db.execute('BEGIN IMMEDIATE')
        row = get(db, 'sales', identifier)
        selected = quote_pilot.quote_id(db)
        if selected == identifier and row['status'] != 'Rejected':
            return view(db, row, actor, history=True)
        if row['status'] != 'Pending review':
            raise HTTPException(409, 'Select a pending sales quotation')
        if not pilot_slot_available(db, selected):
            raise HTTPException(409, 'Only a rejected draft with no prior approval can be replaced in this pilot')
        blockers = sales_blockers(db, json.loads(row['payload']), actor, identifier, check_pilot_scope=False)
        if blockers:
            raise HTTPException(409, {'blockers': blockers})
        db.execute("""INSERT INTO settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (quote_pilot.KEY, str(identifier)))
        if selected is None:
            audit(db, identifier, actor['id'], 'Pilot designated', 'Super Admin selected this draft for the pilot')
        else:
            audit(db, selected, actor['id'], 'Pilot superseded', f'Replaced by draft #{identifier}')
            audit(db, identifier, actor['id'], 'Pilot designated', f'Replaces rejected draft #{selected}')
        return view(db, row, actor, history=True)


def source_path(digest):
    return database_path().parent / 'export-quote-sources' / digest


def source_available(payload):
    evidence = payload.get('source_file')
    return evidence is not None and source_path(evidence['sha256']).is_file()


@router.post('/records/{kind}/{identifier}/source')
def attach_source(kind: Literal['freight', 'sales'], identifier: int,
                  file: UploadFile = File(...), actor=Depends(pilot_admin)):
    name = Path((file.filename or '').replace('\\', '/')).name
    content = file.file.read(MAX_FILE_BYTES + 1)
    try:
        validate_attachment(name, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    fingerprint = sha256(content).hexdigest()
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = get(db, kind, identifier)
        payload = json.loads(row['payload'])
        existing = payload.get('source_file')
        if existing and existing['sha256'] == fingerprint:
            return view(db, row, actor, history=True)
        if existing or row['status'] != 'Pending review':
            raise HTTPException(409, 'Source evidence is fixed. Create a new record for changed evidence.')
        target = source_path(fingerprint)
        target.parent.mkdir(mode=0o700, exist_ok=True)
        if not target.is_file():
            with NamedTemporaryFile(dir=target.parent, delete=False) as out:
                temporary = Path(out.name)
                try:
                    out.write(content)
                    out.close()
                    temporary.replace(target)
                finally:
                    temporary.unlink(missing_ok=True)
        payload['source_file'] = {'name': name, 'sha256': fingerprint}
        db.execute('UPDATE export_records SET payload=? WHERE id=?', (json.dumps(payload), identifier))
        audit(db, identifier, actor['id'], 'Source attached', fingerprint)
        return view(db, get(db, kind, identifier), actor, history=True)


@router.get('/records/{kind}/{identifier}/source')
def download_source(kind: Literal['freight', 'sales'], identifier: int, actor=Depends(pilot_admin)):
    with connection() as db:
        evidence = json.loads(get(db, kind, identifier)['payload']).get('source_file')
    if evidence is None:
        raise HTTPException(404, 'No source attachment')
    target = source_path(evidence['sha256'])
    if not target.is_file():
        raise HTTPException(404, 'Source attachment is unavailable')
    return FileResponse(target, filename=evidence['name'], media_type='application/octet-stream',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
