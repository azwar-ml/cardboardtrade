"""Staff-only, provenance-backed buyer price context; never feeds quote pricing."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from agents.supplier_discovery.extraction import url_exclusion
from core.auth import require_console
from core.db import connection, now
from core.roles import BUYER_WORK_ROLES
from .deal_threads import deal

router = APIRouter(prefix='/api/v1/buyer-rfq/deal-threads')
PriceSource = Literal['buyer_quote', 'buyer_invoice', 'public_listing', 'public_tender']
DeliveryBasis = Literal['EXW', 'FOB', 'CFR', 'CIF', 'DAP', 'DDP', 'Unknown']


class PriceEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_kind: PriceSource
    product_description: str = Field(min_length=3, max_length=240)
    specification: str = Field('', max_length=2000)
    quantity: Decimal = Field(gt=0, le=Decimal('1000000000000'))
    quantity_unit: str = Field(min_length=1, max_length=32)
    total_price: Decimal = Field(gt=0, le=Decimal('1000000000000'))
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    delivery_basis: DeliveryBasis
    shipping_included: bool
    tax_included: bool
    observed_on: date
    source_label: str = Field(min_length=2, max_length=180)
    source_url: Optional[HttpUrl] = None
    document_id: Optional[str] = Field(None, min_length=1, max_length=120)
    source_terms_confirmed: bool = False

    @field_validator('quantity_unit', 'source_label', 'product_description', mode='before')
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode='after')
    def validate_evidence_source(self):
        buyer_evidence = self.source_kind in ('buyer_quote', 'buyer_invoice')
        if buyer_evidence and (not self.document_id or self.source_url or self.source_terms_confirmed):
            raise ValueError('Link an approved buyer document for buyer quote or invoice evidence')
        if not buyer_evidence and (self.document_id or not self.source_url or not self.source_terms_confirmed):
            raise ValueError('Public evidence needs a source URL and confirmed source terms')
        if self.source_url:
            parsed = urlsplit(str(self.source_url))
            if parsed.scheme != 'https' or parsed.username or parsed.password:
                raise ValueError('Price evidence URLs must use HTTPS and cannot include credentials')
            blocked = url_exclusion(str(self.source_url))
            if blocked:
                raise ValueError('This directory source cannot be stored as price evidence: ' + blocked)
        if self.total_price.quantize(Decimal('.01'), rounding=ROUND_HALF_UP) != self.total_price:
            raise ValueError('Total price can have at most two decimal places')
        return self


def actor(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, BUYER_WORK_ROLES)


def describe(row):
    result = dict(row)
    result['source_terms_confirmed'] = bool(result['source_terms_confirmed'])
    result['shipping_included'] = bool(result['shipping_included'])
    result['tax_included'] = bool(result['tax_included'])
    return result


def assigned_deal(conn, rfq_id, user):
    # Uses the same assignment and account checks as the staff conversation workspace.
    from .deal_threads import deal as ensure_deal
    return ensure_deal(conn, rfq_id, staff=user)


@router.get('/{rfq_id}/price-evidence')
def list_price_evidence(rfq_id: str, request: Request, user=Depends(actor)):
    with connection() as conn:
        assigned_deal(conn, rfq_id, user)
        rows = conn.execute("""SELECT e.*,u.name recorded_by_name,
            (SELECT decision FROM buyer_price_evidence_reviews v WHERE v.evidence_id=e.id ORDER BY v.id DESC LIMIT 1) review_decision,
            (SELECT note FROM buyer_price_evidence_reviews v WHERE v.evidence_id=e.id ORDER BY v.id DESC LIMIT 1) review_note,
            (SELECT created_at FROM buyer_price_evidence_reviews v WHERE v.evidence_id=e.id ORDER BY v.id DESC LIMIT 1) reviewed_at
            FROM buyer_price_evidence e JOIN users u ON u.id=e.recorded_by
            WHERE e.rfq_id=? ORDER BY e.id DESC""", (rfq_id,)).fetchall()
        docs = conn.execute("""SELECT d.id,d.name,d.created_at FROM buyer_portal_documents d
            JOIN buyer_portal_document_reviews v ON v.id=(SELECT max(v2.id) FROM buyer_portal_document_reviews v2 WHERE v2.document_id=d.id)
            WHERE d.rfq_id=? AND d.sender='buyer' AND v.decision='approved' ORDER BY d.created_at DESC""", (rfq_id,)).fetchall()
        return {'items': [describe(r) for r in rows], 'approved_buyer_documents': [dict(r) for r in docs]}


@router.post('/{rfq_id}/price-evidence', status_code=201)
def record_price_evidence(rfq_id: str, body: PriceEvidence, request: Request, response: Response, user=Depends(actor)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        assigned_deal(conn, rfq_id, user)
        action_key = request.headers.get('idempotency-key')
        if not action_key or len(action_key) > 120:
            raise HTTPException(422, 'Provide a valid Idempotency-Key header')
        price_minor = int((body.total_price * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        existing = conn.execute('SELECT * FROM buyer_price_evidence WHERE action_key=?', (request.headers.get('idempotency-key'),)).fetchone()
        if existing:
            if existing['rfq_id'] != rfq_id:
                raise HTTPException(409, 'Idempotency key belongs to another request')
            matches = (existing['source_kind'] == body.source_kind
                       and existing['product_description'] == body.product_description
                       and existing['specification'] == body.specification
                       and existing['quantity'] == str(body.quantity)
                       and existing['quantity_unit'] == body.quantity_unit
                       and existing['price_minor'] == price_minor
                       and existing['currency'] == body.currency
                       and existing['delivery_basis'] == body.delivery_basis
                       and existing['shipping_included'] == int(body.shipping_included)
                       and existing['tax_included'] == int(body.tax_included)
                       and existing['observed_on'] == body.observed_on.isoformat()
                       and existing['source_label'] == body.source_label
                       and existing['source_url'] == (str(body.source_url) if body.source_url else None)
                       and existing['document_id'] == body.document_id
                       and existing['source_terms_confirmed'] == int(body.source_terms_confirmed))
            if not matches:
                raise HTTPException(409, 'Idempotency key was already used with different price evidence')
            response.status_code = 200
            return describe(existing)
        if body.document_id:
            document = conn.execute("""SELECT d.id FROM buyer_portal_documents d
                JOIN buyer_portal_document_reviews v ON v.id=(SELECT max(v2.id) FROM buyer_portal_document_reviews v2 WHERE v2.document_id=d.id)
                WHERE d.id=? AND d.rfq_id=? AND d.sender='buyer' AND v.decision='approved'""",
                (body.document_id, rfq_id)).fetchone()
            if not document:
                raise HTTPException(422, 'Buyer quote or invoice must be an approved buyer document on this request')
        cursor = conn.execute("""INSERT INTO buyer_price_evidence(
            rfq_id,action_key,source_kind,product_description,specification,quantity,quantity_unit,
            price_minor,currency,delivery_basis,shipping_included,tax_included,observed_on,source_label,
            source_url,document_id,source_terms_confirmed,status,recorded_by,recorded_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?)""",
            (rfq_id, action_key, body.source_kind, body.product_description, body.specification,
             str(body.quantity), body.quantity_unit, price_minor, body.currency, body.delivery_basis,
             int(body.shipping_included), int(body.tax_included), body.observed_on.isoformat(), body.source_label,
             str(body.source_url) if body.source_url else None, body.document_id,
             int(body.source_terms_confirmed), user['id'], now()))
        row = conn.execute('SELECT * FROM buyer_price_evidence WHERE id=?', (cursor.lastrowid,)).fetchone()
        return describe(row)


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['approve', 'reject']
    expected_version: int = Field(ge=0)
    note: str = Field(min_length=3, max_length=2000)

    @field_validator('note')
    @classmethod
    def trim_note(cls, value):
        note = value.strip()
        if len(note) < 3:
            raise ValueError('Review note must contain at least three characters')
        return note


@router.post('/{rfq_id}/price-evidence/{evidence_id}/review')
def review_price_evidence(rfq_id: str, evidence_id: int, body: Review, request: Request, user=Depends(actor)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        assigned_deal(conn, rfq_id, user)
        row = conn.execute('SELECT * FROM buyer_price_evidence WHERE id=? AND rfq_id=?', (evidence_id, rfq_id)).fetchone()
        if not row:
            raise HTTPException(404, 'Price evidence not found')
        if row['version'] != body.expected_version:
            raise HTTPException(409, 'Price evidence changed; refresh before reviewing')
        if row['status'] != 'pending_review':
            raise HTTPException(409, 'Only pending price evidence can be reviewed')
        if row['recorded_by'] == user['id']:
            raise HTTPException(403, 'A different staff member must review price evidence')
        status = 'approved' if body.action == 'approve' else 'rejected'
        conn.execute('INSERT INTO buyer_price_evidence_reviews(evidence_id,decision,note,staff_id,created_at) VALUES(?,?,?,?,?)',
                     (evidence_id, status, body.note, user['id'], now()))
        conn.execute('UPDATE buyer_price_evidence SET status=?,version=version+1 WHERE id=?', (status, evidence_id))
        return describe(conn.execute('SELECT * FROM buyer_price_evidence WHERE id=?', (evidence_id,)).fetchone())
