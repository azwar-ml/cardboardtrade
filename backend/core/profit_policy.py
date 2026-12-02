"""The owner's pricing method and profit band, shared by the frontend and the backend (OQ-047).

Three optional rows in the shared `settings` table:
  profit_method      'gross_margin' or 'markup'
  profit_band_min    lowest allowed profit percentage
  profit_band_max    highest allowed profit percentage

Decided 2026-12-02 (D-009): both apps always use gross margin, price = cost / (1 - m), with m between 7 and 12
percent, where cost includes every door-to-door cost. These rows are kept only for history and are ignored.
"""
import sqlite3
from decimal import Decimal, InvalidOperation

KEYS = ('profit_method', 'profit_band_min', 'profit_band_max')
METHODS = ('gross_margin', 'markup')
DEFAULT_METHOD = 'gross_margin'          # backend default while unset
DEFAULT_BAND = (Decimal(7), Decimal(12))  # backend default while unset
QUERY = "SELECT key,value FROM settings WHERE key IN ('profit_band_max','profit_band_min','profit_method') ORDER BY key"


def _decimal(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def read(conn):
    """Current policy. Decided by the owner on 2026-12-02 (D-009): gross margin, 7 to 12 percent, after all
    door-to-door costs. The old settings rows can no longer change it; if they disagree they are reported as
    `settings_conflict` so an admin can see and clear them. Never raises."""
    try:
        values = {row[0]: row[1] for row in conn.execute(QUERY)}
    except sqlite3.OperationalError:
        values = {}
    low, high = DEFAULT_BAND
    stored = (values.get('profit_method'), _decimal(values.get('profit_band_min')), _decimal(values.get('profit_band_max')))
    conflict = any(v is not None for v in stored) and stored != (DEFAULT_METHOD, low, high)
    return {
        'method': DEFAULT_METHOD,
        'band_min': str(low),
        'band_max': str(high),
        'pending': False,
        'decided': 'D-009',
        'settings_conflict': conflict,
        'method_in_use': DEFAULT_METHOD,
        'band_in_use': DEFAULT_BAND,
    }


def effective_minimum(operations_minimum):
    """The minimum margin a quote must reach. The Operations pricing policy can raise the floor inside the owner band,
    but never move it outside 7-12 (D-009). Returns (minimum, warning or '')."""
    low, high = DEFAULT_BAND
    value = _decimal(operations_minimum)
    if value is None:
        return low, ''
    if value < low or value > high:
        return low, (f'Operations pricing policy minimum {value}% is outside the owner band {low}-{high}%. '
                     f'An admin must publish a corrected pricing policy (minimum between {low} and {high}%) in Operations.')
    return value, ''


def public(state):
    """JSON-safe form for API responses."""
    return {**state, 'band_in_use': [str(state['band_in_use'][0]), str(state['band_in_use'][1])]}
