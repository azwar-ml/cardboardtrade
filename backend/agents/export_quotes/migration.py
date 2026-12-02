"""Explicit migration. Take and verify a SQLite backup before adding export tables."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from agents.supplier_discovery.storage import database_path

SCHEMA = (
    """CREATE TABLE export_records (
       id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
       fingerprint TEXT NOT NULL, status TEXT NOT NULL, actor_id INTEGER NOT NULL,
       created_at TEXT NOT NULL, UNIQUE(kind, fingerprint))""",
    """CREATE TABLE export_audit (
       id INTEGER PRIMARY KEY, record_id INTEGER NOT NULL REFERENCES export_records(id),
       actor_id INTEGER NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
       created_at TEXT NOT NULL)""",
)

INDEX = 'CREATE INDEX IF NOT EXISTS export_audit_record ON export_audit(record_id)'


def migrate(path: Path):
    if not path.is_file():
        raise FileNotFoundError(path)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    backup = path.with_name(f'{path.name}.pre-export-{stamp}.bak')
    with closing(sqlite3.connect(path, timeout=30)) as source:
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='export_records'").fetchone():
            if not source.execute("SELECT 1 FROM sqlite_master WHERE name='export_audit'").fetchone():
                raise RuntimeError('Incomplete export schema requires investigation')
            with source:  # additive and safe to repeat: no rows change
                source.execute(INDEX)
            return None
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Export migration backup failed integrity verification')
        source.execute('PRAGMA foreign_keys=ON')
        with source:
            source.execute('BEGIN IMMEDIATE')
            before = source.execute('PRAGMA foreign_key_check').fetchall()
            for statement in (*SCHEMA, INDEX):
                source.execute(statement)
            if source.execute('PRAGMA foreign_key_check').fetchall() != before:
                raise RuntimeError('Export migration changed foreign-key integrity')
            if source.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Export migration failed integrity verification')
    return backup


if __name__ == '__main__':
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / '.env')
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', type=Path, default=database_path())
    args = parser.parse_args()
    print(migrate(args.database) or 'Export schema already present')
