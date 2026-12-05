import sqlite3
from contextlib import closing

from core.role_migration import migrate


def test_role_upgrade_keeps_legacy_ids_and_foreign_keys(tmp_path):
    path = tmp_path / 'trade.db'
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
          CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT NOT NULL UNIQUE,role TEXT CHECK(role IN ('admin','sales')));
          CREATE TABLE sessions(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id) ON DELETE CASCADE);
          CREATE INDEX user_roles_index ON users(role);
          INSERT INTO users VALUES(8,'admin@example.test','admin'),(9,'sales@example.test','sales');
          INSERT INTO sessions VALUES(1,8),(2,9);
        """)
    backup = migrate(path)
    assert migrate(path) is None
    with closing(sqlite3.connect(backup)) as original, closing(sqlite3.connect(path)) as conn, conn:
        conn.execute('PRAGMA foreign_keys=ON')
        assert conn.execute('SELECT * FROM sessions').fetchall() == original.execute('SELECT * FROM sessions').fetchall()
        assert conn.execute('SELECT * FROM users').fetchall() == original.execute('SELECT * FROM users').fetchall()
        conn.execute("INSERT INTO users VALUES(10,'manager@example.test','supplier_manager'),(11,'finance@example.test','finance')")
        assert not conn.execute('PRAGMA foreign_key_check').fetchall()
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='user_roles_index'").fetchone()
