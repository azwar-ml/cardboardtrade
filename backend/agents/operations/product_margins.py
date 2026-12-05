"""Managed minimum gross margins for published catalog products."""
from decimal import Decimal
from sqlite3 import OperationalError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from agents.supplier_discovery.api import supplier_reviewer
from core.db import connection, now
from core.profit_policy import DEFAULT_BAND
from .pricing import StrictModel

router = APIRouter(prefix='/api/v1/operations/product-margins')
PREFIX = 'product_margin:'


def minimums(conn):
    try:
        rows = conn.execute("SELECT key,value FROM settings WHERE key GLOB 'product_margin:[0-9]*'")
    except OperationalError as exc:
        if 'no such table: settings' in str(exc):
            return {}
        raise
    return {int(key[len(PREFIX):]): Decimal(value) for key, value in rows}


class ProductMargin(StrictModel):
    minimum_margin: Decimal = Field(ge=DEFAULT_BAND[0], le=DEFAULT_BAND[1], decimal_places=4)


@router.get('')
def products(page: int = Query(1, ge=1, le=100000), actor=Depends(supplier_reviewer)):
    with connection() as conn:
        rows = conn.execute("""SELECT p.id, json_extract(p.data,'$.name') name, s.value minimum_margin
            FROM catalog_products p LEFT JOIN settings s ON s.key=? || p.id
            ORDER BY p.id DESC LIMIT 51 OFFSET ?""", (PREFIX, (page-1)*50)).fetchall()
        return {'items': [dict(row) for row in rows[:50]], 'has_more': len(rows) > 50}


@router.post('/{catalog_id}')
def configure(catalog_id: int, change: ProductMargin, actor=Depends(supplier_reviewer)):
    with connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        principal = conn.execute('SELECT role FROM users WHERE id=? AND active=1', (actor['id'],)).fetchone()
        if principal is None or principal['role'] not in ('admin', 'supplier_manager'):
            raise HTTPException(403, 'Product margin permission required')
        if not conn.execute('SELECT 1 FROM catalog_products WHERE id=?', (catalog_id,)).fetchone():
            raise HTTPException(404, 'Published catalog product not found')
        value = str(change.minimum_margin)
        key = PREFIX + str(catalog_id)
        previous = conn.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        if previous is None or previous['value'] != value:
            conn.execute("""INSERT INTO settings(key,value) VALUES(?,?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, value))
            detail = f"Catalog product #{catalog_id} minimum margin set to {value}%"
            conn.execute("INSERT INTO ops_audit(agent,action,actor_id,created_at) VALUES('pricing',?,?,?)",
                         (detail, actor['id'], now()))
    return {'id': catalog_id, 'minimum_margin': value}
