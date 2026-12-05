"""Extend the legacy console role constraint on an explicitly selected SQLite database."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

OLD_ROLES = re.compile(r"role\s+IN\s*\(\s*'admin'\s*,\s*'sales'\s*\)", re.IGNORECASE)
NEW_ROLES = "role IN ('admin','supplier_manager','sales','finance')"


def migrate(path):
    if not path.is_file():
        raise ValueError('The selected trade database does not exist')
    with closing(sqlite3.connect(path, timeout=30)) as conn:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        if not row:
            raise ValueError('The selected database has no console users table')
        original = row[0]
        if NEW_ROLES in original:
            return None
        updated, changed = OLD_ROLES.subn(NEW_ROLES, original, count=1)
        if not changed:
            raise ValueError('The existing console role constraint is not recognized')
        temporary = re.sub(r'^CREATE TABLE (?:"users"|users)(?=\s*\()', 'CREATE TABLE users_rbac_upgrade', updated,
                           count=1, flags=re.IGNORECASE)
        if temporary == updated:
            raise ValueError('The existing users table declaration is not recognized')
        backup = path.with_name(f'{path.name}.pre-rbac-{uuid4().hex}.bak')
        with closing(sqlite3.connect(backup)) as target:
            conn.backup(target)
            if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Console role migration backup failed integrity verification')
        conn.execute('PRAGMA foreign_keys=OFF')
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0] != original:
                raise RuntimeError('Users schema changed during migration. Retry against the current database.')
            dependants = conn.execute(
                "SELECT sql FROM sqlite_master WHERE tbl_name='users' AND type IN ('index','trigger') AND sql IS NOT NULL",
            ).fetchall()
            conn.execute(temporary)
            conn.execute('INSERT INTO users_rbac_upgrade SELECT * FROM users')
            conn.execute('DROP TABLE users')
            conn.execute('ALTER TABLE users_rbac_upgrade RENAME TO users')
            for sql, in dependants:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
                raise RuntimeError('Console role migration found invalid foreign keys')
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', type=Path, required=True)
    args = parser.parse_args()
    print(migrate(args.database) or 'Console role constraint already current')
