"""Initialize or upgrade the single-host trade database before starting services."""
import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from core.db import database_path
from core.migrate import run_migrations
from core.role_migration import migrate as migrate_roles


def check(conn):
    if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise RuntimeError('SQLite integrity check failed')
    if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise RuntimeError('SQLite foreign key check failed')


def initialize():
    from agents.export_quotes.migration import migrate as migrate_export
    from agents.supplier_discovery.portal_migration import migrate as migrate_portal

    path = database_path()
    # Windows 3.12 applies a special ACL for 0700. Inherit the parent
    # directory's ACL there so the configured service can open the database.
    mode = 0o777 if os.name == 'nt' else 0o700
    path.parent.mkdir(mode=mode, parents=True, exist_ok=True)
    backup = None
    existed = path.is_file()
    with closing(sqlite3.connect(path, timeout=30)) as conn:
        if existed:
            check(conn)
            backup = path.with_name(f'{path.name}.pre-release-{uuid4().hex}.bak')
            os.close(os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
                check(target)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA foreign_keys=ON')
        with conn:
            schema = Path(__file__).with_name('console.sql').read_text(encoding='utf-8')
            conn.executescript('BEGIN IMMEDIATE;\n' + schema)
            columns = {row[1] for row in conn.execute('PRAGMA table_info(login_attempts)')}
            if 'updated_at' not in columns:
                conn.execute('ALTER TABLE login_attempts ADD COLUMN updated_at TEXT')

    migrate_roles(path)
    run_migrations()
    migrate_portal(path)
    migrate_export(path)
    with closing(sqlite3.connect(path)) as conn:
        check(conn)
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    result = initialize()
    print(f'Database initialized and checked. Backup: {result.name}' if result else
          'Fresh database initialized and checked.')
