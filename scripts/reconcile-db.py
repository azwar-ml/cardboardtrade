"""Compare table row counts of a backup with the live database. Read-only; prints counts only, never row data.

Usage (repo root):  backend\\.venv\\Scripts\\python scripts\\reconcile-db.py <backup.bak> [frontend\\data\\trade.db]
Exit code 1 if any table lost rows or the live database fails its integrity check.
"""
import sqlite3
import sys


def counts(path):
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    try:
        names = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {name: conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in names}, conn.execute('PRAGMA integrity_check').fetchone()[0]
    finally:
        conn.close()


def main():
    backup, live = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else 'frontend/data/trade.db')
    before, _ = counts(backup)
    after, integrity = counts(live)
    lost = {t: (before[t], after.get(t)) for t in before if after.get(t, 0) < before[t]}
    print('tables', len(after), 'rows', sum(after.values()), 'integrity', integrity)
    print('lost rows:', lost)
    print('new tables:', sorted(set(after) - set(before)))
    print('tables with new rows:', sorted(t for t in before if after.get(t, 0) > before[t]))
    sys.exit(1 if lost or integrity != 'ok' else 0)


if __name__ == '__main__':
    main()
