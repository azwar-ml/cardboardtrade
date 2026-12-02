"""Console session lookup shared by every agent API.

The browser cookie holds the raw token. The database holds only sha256(token),
so a copy of the database cannot be used to sign in. Old rows that still hold a
raw token never match, so those users simply sign in again. Nothing is deleted.
"""
import hashlib

from .db import now

_FIELDS = {'id', 'name', 'email', 'role'}


def session_hash(token):
    return hashlib.sha256(str(token).encode('utf-8')).hexdigest()


def session_user(conn, token, fields=('id', 'role')):
    """Return the active user row for a session cookie, or None.

    `fields` picks which users columns to return (id, name, email, role).
    Callers keep their own role rules; this only answers "who is signed in".
    """
    if not token or not isinstance(token, str):
        return None
    bad = set(fields) - _FIELDS
    if bad:
        raise ValueError(f'Unsupported user fields: {sorted(bad)}')
    columns = ','.join(f'u.{name}' for name in fields)
    return conn.execute(
        f'SELECT {columns} FROM sessions s JOIN users u ON u.id=s.user_id '
        'WHERE s.token=? AND s.expires_at>? AND u.active=1',
        (session_hash(token), now())).fetchone()


CLIENT_IP_HEADER = 'x-cardboard-client-ip'


def client_ip(request):
    """Address used for per-visitor rate limits.

    The Next.js server makes the call, so request.client.host is always the
    Next server. When CARDBOARD_TRUST_CLIENT_IP_HEADER=1 (and only then), use the
    real visitor address that the Next server forwards in x-cardboard-client-ip.
    Turn it on only when the backend cannot be reached except through Next.
    """
    import os
    if os.getenv('CARDBOARD_TRUST_CLIENT_IP_HEADER') == '1':
        value = (request.headers.get(CLIENT_IP_HEADER) or '').strip()[:64]
        if value:
            return value
    return request.client.host if request.client else 'unknown'


def trusted_client_ip(request):
    """The real visitor address, or None when it cannot be trusted.

    Use this for limits that must be per visitor: without a trusted header every
    visitor looks like the Next server, so a per-visitor limit would become one
    limit for the whole site (found in the 2026-12-01 final review).
    """
    import os
    if os.getenv('CARDBOARD_TRUST_CLIENT_IP_HEADER') != '1':
        return None
    value = (request.headers.get(CLIENT_IP_HEADER) or '').strip()[:64]
    return value or None
