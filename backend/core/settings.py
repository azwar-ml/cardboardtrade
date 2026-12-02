"""Secret and setting lookup: real environment first, then the backend/.env file.

Rules (2026-12-01):
- A variable that is present in the process environment wins, even when it is blank.
  So `GEMINI_API_KEY_1=` really switches that key off for one process.
- `CARDBOARD_DISABLE_PROVIDERS=1` blanks every provider key (any name containing
  `API_KEY`), whatever the environment or `.env` says. Use it for QA and offline runs.
"""
import os
from pathlib import Path

from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parents[1] / '.env'


def providers_disabled():
    return os.environ.get('CARDBOARD_DISABLE_PROVIDERS', '').strip().lower() in ('1', 'true', 'yes', 'on')


def is_provider_key(name):
    return 'API_KEY' in str(name).upper()


def secret(name, file_values=None, default=''):
    """Return a stripped value. `file_values` lets callers pass an already-loaded .env mapping."""
    if providers_disabled() and is_provider_key(name):
        return default
    if name in os.environ:
        value = os.environ[name]
    else:
        if file_values is None:
            file_values = dotenv_values(ENV_PATH)
        value = file_values.get(name)
    value = str(value).strip() if value is not None else ''
    return value or default


def merged_values(file_values):
    """The .env mapping with real environment values (blank ones included) laid over any name it knows."""
    merged = dict(file_values)
    for name in list(merged):
        if name in os.environ:
            merged[name] = os.environ[name]
        if providers_disabled() and is_provider_key(name):
            merged[name] = ''
    return merged
