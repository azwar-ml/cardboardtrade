"""Explicit staff publication of buyer-safe cards from approved supplier stock."""

from typing import Optional
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from core.roles import SUPPLIER_REVIEW_ROLES
from .portal import (RECORDS, audit, controlled_test_vendors, eligible_stock, ready, require_supplier_assignment,
                     router, supplier_reviewer)
from .storage import connection, now


def listing_ready(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_buyer_listings'").fetchone():
        raise HTTPException(503, 'Apply the supplier portal migration to enable buyer listings')


def listed_stock(conn, stock_id):
    for lot in eligible_stock(conn, stock_id=stock_id):
        if lot['vendor_id'] not in controlled_test_vendors(conn):
            return lot
    return None


class ListingChange(BaseModel):
    visible: bool
    expected_revision_id: int = Field(gt=0)
    expected_approval_id: Optional[int] = Field(default=None, gt=0)
    title: str = Field(default='', max_length=100)


@router.get('/admin/stock/{stock_id}/buyer-listing')
def listing_status(stock_id: int, actor=Depends(supplier_reviewer)):
    with connection() as conn:
        ready(conn)
        listing_ready(conn)
        conn.execute('BEGIN')
        row = conn.execute(RECORDS + " WHERE r.id=? AND r.kind='stock'", (stock_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Stock lot not found')
        require_supplier_assignment(conn, actor, row['vendor_id'])
        lot = listed_stock(conn, stock_id)
        listing = conn.execute('SELECT * FROM supplier_buyer_listings WHERE stock_id=?', (stock_id,)).fetchone()
        live = bool(lot and listing and listing['visible']
                    and listing['revision_id'] == lot['revision_id'] and listing['approval_id'] == lot['approval_id'])
    return {
        'eligible': lot is not None, 'live': live, 'revision_id': row['revision_id'],
        'approval_id': lot['approval_id'] if lot else None,
        'title': listing['title'] if listing else '',
        'reference': listing['reference'] if listing else None,
        'selected': bool(listing and listing['visible']),
    }


@router.post('/admin/stock/{stock_id}/buyer-listing')
def change_listing(stock_id: int, body: ListingChange, actor=Depends(supplier_reviewer)):
    with connection() as conn:
        ready(conn)
        listing_ready(conn)
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute(RECORDS + " WHERE r.id=? AND r.kind='stock'", (stock_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Stock lot not found')
        require_supplier_assignment(conn, actor, row['vendor_id'])
        if row['revision_id'] != body.expected_revision_id:
            raise HTTPException(409, 'The stock changed. Refresh and review the current lot.')
        listing = conn.execute('SELECT * FROM supplier_buyer_listings WHERE stock_id=?', (stock_id,)).fetchone()
        if not body.visible:
            if listing and listing['visible']:
                conn.execute('UPDATE supplier_buyer_listings SET visible=0,updated_at=? WHERE stock_id=?', (now(), stock_id))
                audit(conn, row['vendor_id'], actor['id'], 'Buyer listing hidden', listing['reference'])
            return {'ok': True}
        title = ' '.join(body.title.split())
        if len(title) < 3:
            raise HTTPException(422, 'Enter the product name that buyers should see')
        lot = listed_stock(conn, stock_id)
        if not lot or lot['approval_id'] != body.expected_approval_id:
            raise HTTPException(409, 'Review the current eligible lot before publishing')
        same_publication = bool(listing and (listing['revision_id'], listing['approval_id'], listing['title'])
                                == (lot['revision_id'], lot['approval_id'], title))
        if same_publication and listing['visible']:
            return {'ok': True}
        from agents.operations.api import enforce_action
        enforce_action(conn, 'catalog_publication', f'buyer-listing:{stock_id}', actor['id'],
                       [lot['revision_id'], lot['approval_id']], allowed_roles=SUPPLIER_REVIEW_ROLES)
        reference = listing['reference'] if same_publication else 'CP-' + uuid4().hex[:12].upper()
        conn.execute("""
            INSERT INTO supplier_buyer_listings(stock_id,reference,revision_id,approval_id,title,visible,updated_at)
            VALUES(?,?,?,?,?,1,?)
            ON CONFLICT(stock_id) DO UPDATE SET reference=excluded.reference,revision_id=excluded.revision_id,approval_id=excluded.approval_id,
              title=excluded.title,visible=1,updated_at=excluded.updated_at
        """, (stock_id, reference, lot['revision_id'], lot['approval_id'], title, now()))
        audit(conn, row['vendor_id'], actor['id'], 'Buyer listing published', f"{reference} · stock revision {lot['revision_id']}")
    return {'ok': True}


def visible_cards(conn, reference=None):
    ready(conn)
    listing_ready(conn)
    private = controlled_test_vendors(conn)
    sql = 'SELECT stock_id,reference,title FROM supplier_buyer_listings WHERE visible=1'
    rows = conn.execute(sql + ' AND reference=?', (reference,)) if reference else conn.execute(sql)
    cards = {row['stock_id']: row for row in rows}
    if not cards:
        return []
    items = []
    for lot in eligible_stock(conn, published_only=True, stock_id=next(iter(cards)) if reference else None):
        if lot['vendor_id'] in private:
            continue
        card = cards[lot['id']]
        info = lot['product_info']
        size = [lot.get(f'{axis}_mm') for axis in ('length', 'width', 'height')]
        if not all(size):
            size = [info.get(f'{axis}_mm') for axis in ('length', 'width', 'height')]
        items.append({
            'reference': card['reference'], 'title': card['title'],
            'size_mm': size if all(size) else None, 'ply': info.get('ply'), 'gsm': info.get('gsm'),
        })
    return items


@router.get('/public/buyer-listings')
def public_listings():
    with connection() as conn:
        conn.execute('BEGIN')
        return {'items': visible_cards(conn)}
