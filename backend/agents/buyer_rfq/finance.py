"""Private receivables keyed to the buyer's accepted quotation."""
from datetime import date
from decimal import Decimal
import json
import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request
from pydantic import Field

from core.auth import require_console
from core.db import connection, now
from core.roles import FINANCE_ROLES
from .portal import Input

router = APIRouter(prefix='/api/v1/buyer-rfq/finance')
PAGE_SIZE = 40
REFERENCE = r'^[A-Za-z0-9][A-Za-z0-9 ./_-]{0,79}$'
MONEY = r'^[0-9]{1,13}(?:\.[0-9]{1,2})?$'
QUOTE_SELECT = """SELECT q.reference,q.payload,r.buyer_company company,
    i.number,i.currency,i.total_minor,i.issued_on,i.due_on,i.recorded_at,
    COALESCE((SELECT SUM(p.amount_minor) FROM buyer_invoice_payments p
        WHERE p.quote_reference=q.reference AND p.reversed_at IS NULL),0) paid_minor
    FROM buyer_portal_quotes q JOIN buyer_rfqs r ON r.id=q.rfq_id
    LEFT JOIN buyer_invoices i ON i.quote_reference=q.reference WHERE q.response='accepted'"""


def finance_user(request: Request, cp_session: Annotated[str | None, Cookie()] = None):
    return require_console(request, cp_session, FINANCE_ROLES)


def check_schema(conn):
    if conn.execute("""SELECT count(*) FROM sqlite_master WHERE type='table'
        AND name IN ('buyer_portal_quotes','buyer_invoices','buyer_invoice_payments')""").fetchone()[0] != 3:
        raise HTTPException(503, 'Run the buyer RFQ migration to enable Finance')


def accepted_quote(conn, reference):
    row = conn.execute(QUOTE_SELECT + ' AND q.reference=?', (reference,)).fetchone()
    if not row:
        raise HTTPException(404, 'Accepted quotation not found')
    return row


def money(minor: int) -> str:
    return f'{minor // 100}.{minor % 100:02}'


def quote_summary(row):
    terms = json.loads(row['payload'])
    invoice = None
    if row['number']:
        outstanding = row['total_minor'] - row['paid_minor']
        invoice = {'number': row['number'], 'currency': row['currency'], 'total': money(row['total_minor']),
                   'paid': money(row['paid_minor']), 'balance': money(outstanding), 'issued_on': row['issued_on'],
                   'due_on': row['due_on'], 'recorded_at': row['recorded_at']}
    return {'reference': row['reference'], 'company': row['company'], 'product': terms['product'],
            'quote_currency': terms['currency'], 'quote_total': str(terms['total']), 'invoice': invoice}


class Invoice(Input):
    number: str = Field(pattern=REFERENCE)
    issued_on: date
    due_on: date


class Payment(Input):
    action_key: UUID
    reference: str = Field(pattern=REFERENCE)
    amount: str = Field(pattern=MONEY)
    received_on: date


class Reversal(Input):
    reason: str = Field(min_length=3, max_length=500)


@router.get('/quotes')
def list_quotes(page: Annotated[int, Query(ge=1, le=100000)] = 1, actor=Depends(finance_user)):
    with connection() as conn:
        check_schema(conn)
        rows = conn.execute(QUOTE_SELECT + ' ORDER BY q.rowid DESC LIMIT ? OFFSET ?',
                            (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE)).fetchall()
    return {'items': [quote_summary(row) for row in rows[:PAGE_SIZE]], 'has_more': len(rows) > PAGE_SIZE}


@router.get('/quotes/{reference}')
def quote_ledger(reference: str, actor=Depends(finance_user)):
    with connection() as conn:
        check_schema(conn)
        conn.execute('BEGIN')
        result = quote_summary(accepted_quote(conn, reference))
        payments = conn.execute("""SELECT id,reference,amount_minor,received_on,recorded_at,reversed_at,reversal_reason
            FROM buyer_invoice_payments WHERE quote_reference=? ORDER BY id DESC""", (reference,)).fetchall()
    result['payments'] = [{**dict(row), 'amount': money(row['amount_minor'])} for row in payments]
    return result


@router.post('/quotes/{reference}/invoice', status_code=201)
def record_invoice(reference: str, body: Invoice, actor=Depends(finance_user)):
    if body.issued_on > date.today() or body.due_on < body.issued_on:
        raise HTTPException(422, 'Use an issue date on or before today and a due date on or after the issue date')
    issued_on, due_on = body.issued_on.isoformat(), body.due_on.isoformat()
    with connection() as conn:
        check_schema(conn)
        conn.execute('BEGIN IMMEDIATE')
        row = accepted_quote(conn, reference)
        if row['number']:
            if (row['number'].lower(), row['issued_on'], row['due_on']) == (body.number.lower(), issued_on, due_on):
                return {'number': row['number']}
            raise HTTPException(409, 'An invoice is already recorded for this quotation')
        if conn.execute('SELECT 1 FROM buyer_invoices WHERE number=?', (body.number,)).fetchone():
            raise HTTPException(409, 'This invoice number is already in use')
        terms = json.loads(row['payload'])
        total = str(terms['total'])
        if terms['currency'] not in ('USD', 'PKR') or not re.fullmatch(MONEY, total) or Decimal(total) <= 0:
            raise HTTPException(409, 'The accepted quotation has an unsupported amount or currency')
        conn.execute("""INSERT INTO buyer_invoices
            (quote_reference,number,currency,total_minor,issued_on,due_on,recorded_by,recorded_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (reference, body.number, terms['currency'], int(Decimal(total) * 100), issued_on, due_on, actor['id'], now()))
    return {'number': body.number}


@router.post('/quotes/{reference}/payments', status_code=201)
def record_payment(reference: str, body: Payment, actor=Depends(finance_user)):
    amount = int(Decimal(body.amount) * 100)
    if amount <= 0 or body.received_on > date.today():
        raise HTTPException(422, 'Use a positive amount and a receipt date on or before today')
    received_on = body.received_on.isoformat()
    with connection() as conn:
        check_schema(conn)
        conn.execute('BEGIN IMMEDIATE')
        quote = accepted_quote(conn, reference)
        if not quote['number']:
            raise HTTPException(409, 'Record the invoice before recording a payment')
        request_id = str(body.action_key)
        previous = conn.execute("""SELECT id,quote_reference,reference,amount_minor,received_on
            FROM buyer_invoice_payments WHERE action_key=?""", (request_id,)).fetchone()
        if previous:
            if (previous['quote_reference'], previous['reference'].lower(), previous['amount_minor'], previous['received_on']) == (
                reference, body.reference.lower(), amount, received_on
            ):
                return {'id': previous['id']}
            raise HTTPException(409, 'This submission was already used for a different payment')
        existing = conn.execute("""SELECT 1 FROM buyer_invoice_payments
            WHERE quote_reference=? AND reference=? AND reversed_at IS NULL""", (reference, body.reference)).fetchone()
        if existing:
            raise HTTPException(409, 'This receipt reference already has an active payment')
        if amount > quote['total_minor'] - quote['paid_minor']:
            raise HTTPException(422, 'The payment exceeds the outstanding balance')
        payment = conn.execute("""INSERT INTO buyer_invoice_payments
            (action_key,quote_reference,reference,amount_minor,received_on,recorded_by,recorded_at)
            VALUES(?,?,?,?,?,?,?) RETURNING id""",
            (request_id, reference, body.reference, amount, received_on, actor['id'], now())).fetchone()
    return {'id': payment['id']}


@router.post('/quotes/{reference}/payments/{payment_id}/reverse')
def reverse_payment(reference: str, payment_id: int, body: Reversal, actor=Depends(finance_user)):
    with connection() as conn:
        check_schema(conn)
        conn.execute('BEGIN IMMEDIATE')
        accepted_quote(conn, reference)
        payment = conn.execute("""SELECT reversed_at,reversal_reason FROM buyer_invoice_payments
            WHERE id=? AND quote_reference=?""", (payment_id, reference)).fetchone()
        if not payment:
            raise HTTPException(404, 'Payment not found')
        if payment['reversed_at']:
            if payment['reversal_reason'] != body.reason:
                raise HTTPException(409, 'This payment was already reversed')
            return {'ok': True}
        conn.execute("""UPDATE buyer_invoice_payments SET reversed_by=?,reversed_at=?,reversal_reason=? WHERE id=?""",
                     (actor['id'], now(), body.reason, payment_id))
    return {'ok': True}
