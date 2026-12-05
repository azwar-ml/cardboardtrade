"""Fail-closed authorization for a single supervised export sales quote."""
import os
from decimal import Decimal, InvalidOperation

from core.profit_policy import DEFAULT_BAND

KEY = 'export_quote_pilot_record'


def enabled():
    return os.getenv('CARDBOARD_QUOTE_PILOT', '').strip() == '1'


def default_margin():
    low, high = DEFAULT_BAND
    try:
        value = Decimal(os.getenv('CARDBOARD_PILOT_MINIMUM_MARGIN', '').strip())
    except InvalidOperation:
        value = None
    if value is not None and value.is_finite() and low <= value <= high:
        return value, ''
    return low, f'Configure the pilot minimum gross margin between {low} and {high}%'


def quote_id(conn):
    row = conn.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    return int(row[0]) if row and row[0].isdigit() else None
