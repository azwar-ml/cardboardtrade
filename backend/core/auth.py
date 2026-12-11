"""Console session lookup shared by every agent API.

The browser cookie holds the raw token. The database holds only sha256(token),
so a copy of the database cannot be used to sign in. Old rows that still hold a
raw token never match, so those users simply sign in again. Nothing is deleted.
"""
import hashlib
import os
from typing import Optional

from fastapi import Cookie, HTTPException, Request

from .db import connection, now
from .roles import SUPPLIER_COST_ROLES, SUPPLIER_REVIEW_ROLES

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


def require_console(request: Request, cp_session: Optional[str], allowed_roles,
                    fields=('id', 'email', 'role')):
    """Authenticate one shared console session and enforce an explicit role set."""
    if not cp_session:
        raise HTTPException(401, 'Sign in required')
    with connection() as conn:
        user = session_user(conn, cp_session, fields)
    if not user:
        raise HTTPException(401, 'Session expired')
    if user['role'] not in allowed_roles:
        raise HTTPException(403, 'Your console role does not allow this action')
    if request.method != 'GET':
        origin = request.headers.get('origin')
        allowed = {request.url.scheme + '://' + request.url.netloc}
        configured = os.getenv('DISCOVERY_ADMIN_ORIGINS',
                               'http://localhost:3000,http://127.0.0.1:3000')
        allowed.update(value.strip() for value in configured.split(',') if value.strip())
        if origin and origin not in allowed:
            raise HTTPException(403, 'Untrusted origin')
    return dict(user)


def admin(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, {'admin'})


def supplier_reviewer(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, SUPPLIER_REVIEW_ROLES)


def supplier_cost_reader(request: Request, cp_session: Optional[str] = Cookie(default=None)):
    return require_console(request, cp_session, SUPPLIER_COST_ROLES)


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
