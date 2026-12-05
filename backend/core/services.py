"""Which agents (services) and background workers one process runs, chosen by environment variables.

With nothing set, everything runs, exactly as before.
"""
import os

SERVICES = ('discovery', 'supplier_portal', 'qualification', 'catalog', 'stock', 'buyer_discovery', 'buyer_intent',
            'buyer_rfq', 'buyer_matching', 'export_quotes', 'operations')
# Workers share the service names; not every service has one.
WORKERS = ('discovery', 'qualification', 'catalog', 'stock', 'buyer_discovery', 'buyer_intent', 'buyer_matching')

RESEARCH = frozenset({'discovery', 'qualification', 'buyer_discovery', 'buyer_intent'})


def parse_names(env_name, allowed, environ=None):
    """Read a comma list from the environment. Empty or missing means all. Unknown names fail loudly."""
    raw = (environ if environ is not None else os.environ).get(env_name, '')
    names = [n.strip().lower() for n in raw.split(',') if n.strip()]
    if not names or names == ['all']:
        return tuple(allowed)
    if names == ['none']:
        return ()
    unknown = [n for n in names if n not in allowed]
    if unknown:
        raise ValueError(f"{env_name} has unknown names {unknown}; allowed: {', '.join(allowed)}")
    return tuple(n for n in allowed if n in names)


def profile_names(names, environ):
    profile = environ.get('CARDBOARD_PROFILE', '').strip().lower()
    if profile in ('', 'all'):
        return names
    if profile == 'store':
        return tuple(name for name in names if name not in RESEARCH)
    if profile == 'research':
        return tuple(name for name in names if name in RESEARCH)
    raise ValueError('CARDBOARD_PROFILE must be store, research, or all')


def enabled_services(environ=None):
    env = os.environ if environ is None else environ
    return parse_names('CARDBOARD_SERVICES', profile_names(SERVICES, env), env)


def enabled_workers(environ=None):
    env = os.environ if environ is None else environ
    return parse_names('CARDBOARD_WORKERS', profile_names(WORKERS, env), env)


def flag(name, default=True, environ=None):
    raw = (environ if environ is not None else os.environ).get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in ('0', 'false', 'no', 'off')


def cors_origins(environ=None):
    raw = (environ if environ is not None else os.environ).get('CARDBOARD_CORS_ORIGINS', '')
    origins = [o.strip() for o in raw.split(',') if o.strip()]
    return origins or ['http://localhost:3000', 'http://127.0.0.1:3000']
