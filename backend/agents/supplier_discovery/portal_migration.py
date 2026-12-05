"""Explicit migration. Run against a staging copy before authorizing deployment."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .onboarding import migrate as migrate_applications


def migrate(path):
    migrate_applications(path)
    with closing(sqlite3.connect(path, timeout=30)) as source:
        present = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # Every statement in portal.sql is IF NOT EXISTS, so a database that has the portal but misses a newer table is topped up.
        if {'supplier_profiles', 'supplier_review_assignments', 'supplier_buyer_listings'} <= present:
            return None
        backup = path.with_name(f'{path.name}.pre-supplier-portal-{uuid4().hex}.bak')
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Supplier portal backup failed integrity verification')
        schema = Path(__file__).with_name('portal.sql').read_text(encoding='utf-8')
        source.executescript('BEGIN IMMEDIATE;\n' + schema + '\nCOMMIT;')
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', required=True, type=Path)
    print(migrate(parser.parse_args().database) or 'Supplier portal schema already present')
