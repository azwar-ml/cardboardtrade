"""Shared SQLite helpers. Every agent reaches the one trade.db through these."""
import contextlib
import datetime as dt
import hashlib
import os
import sqlite3
from pathlib import Path


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def database_path():
    frontend = Path(__file__).resolve().parents[2] / 'frontend'
    directory = Path(os.environ.get('TRADE_DATA_DIR') or frontend / 'data').expanduser()
    if not directory.is_absolute():
        directory = frontend / directory
    return (directory / 'trade.db').resolve()


def database_fingerprint():
    # TRADE_DEPLOYMENT_ID lets frontend and backend agree on an identity when they run on different hosts.
    deployment = os.environ.get('TRADE_DEPLOYMENT_ID', '')
    if deployment.strip():
        return hashlib.sha256(deployment.encode('utf-8')).hexdigest()
    return hashlib.sha256(str(database_path()).replace('\\', '/').lower().encode()).hexdigest()


@contextlib.contextmanager
def connection():
    conn = sqlite3.connect(database_path(), timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
