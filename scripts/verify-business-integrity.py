"""Capture and compare read-only whole-table signatures for the canonical database."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / 'frontend' / 'data' / 'trade.db'
OPERATIONS_TABLES = {'ops_policy_versions', 'ops_evaluations', 'ops_decisions', 'ops_audit'}
OPERATIONS_INDEXES = {'ops_policy_latest', 'ops_eval_history', 'ops_audit_history'}
EMAIL_WORKSPACE_TABLES = {'email_message_state', 'email_rfq_processing'}
EMAIL_WORKSPACE_INDEXES = {'email_rfq_processing_status'}
RESEARCH_TABLES = {
    'buyer_discovery_leads', 'buyer_discovery_sources', 'buyer_discovery_activity',
    'buyer_discovery_jobs', 'buyer_discovery_job_reports', 'discovery_jobs', 'discovery_activity',
}


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)


def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'),
                      default=lambda blob: {'blob_hex': blob.hex()}).encode()


def manifest(conn):
    tables = {}
    schema = conn.execute("""SELECT type,name,sql FROM sqlite_master
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name""").fetchall()
    for kind, name, _ in schema:
        if kind != 'table':
            continue
        identifier = '"' + name.replace('"', '""') + '"'
        rows = sorted(hashlib.sha256(encode(row)).digest()
                      for row in conn.execute('SELECT * FROM ' + identifier))
        tables[name] = {'count': len(rows), 'sha256': hashlib.sha256(b''.join(rows)).hexdigest()}
    return {
        'schema_sha256': hashlib.sha256(encode(schema)).hexdigest(),
        'tables': tables,
        'schedule': {
            name: conn.execute('SELECT enabled,interval_seconds,next_run_at FROM ' + name).fetchall()
            for name in ('discovery_schedule', 'buyer_discovery_schedule')
        },
        'key_records': {
            'supplier_candidates': ids(conn, 'discovery_leads'),
            'qualification_evaluations': ids(conn, 'qualification_jobs'),
            'catalog_imports': ids(conn, 'catalog_jobs'),
            'closed_rfqs': [row[0] for row in conn.execute(
                "SELECT rfq_id FROM buyer_rfq_workflow WHERE state='Closed' ORDER BY rfq_id")],
            'stock_messages': ids(conn, 'stock_messages'),
            'email_drafts': ids(conn, 'email_drafts'),
        },
    }


def ids(conn, table):
    return [row[0] for row in conn.execute('SELECT id FROM ' + table + ' ORDER BY id')]


def compare_research_inserts(source, current, baseline, backup_path):
    with closing(connect(backup_path)) as backup:
        if json.loads(json.dumps(manifest(backup))) != baseline:
            raise SystemExit('Backup differs from the verified baseline')
        for field in ('schema_sha256', 'schedule', 'key_records'):
            if json.loads(json.dumps(current[field])) != baseline[field]:
                raise SystemExit(f'Integrity comparison failed for {field}')
        increments = {}
        for table, initial in baseline['tables'].items():
            live = current['tables'][table]
            if initial == live:
                continue
            if table not in RESEARCH_TABLES:
                raise SystemExit(f'Unexpected changes in {table}')
            query = 'SELECT * FROM "' + table.replace('"', '""') + '"'
            old_rows = Counter(encode(row) for row in backup.execute(query))
            new_rows = Counter(encode(row) for row in source.execute(query))
            if old_rows - new_rows:
                raise SystemExit(f'An existing row changed in {table}')
            increments[table] = live['count'] - initial['count']
        if source.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise SystemExit('Canonical database integrity check failed')
        print(json.dumps({'preserved_tables': len(current['tables']), 'research_inserts': increments,
                          'schema_sha256': current['schema_sha256']}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--backup', type=Path)
    actions.add_argument('--compare', action='store_true')
    actions.add_argument('--compare-research-inserts', type=Path, metavar='BACKUP')
    actions.add_argument('--compare-operations-migration', type=Path, metavar='BACKUP')
    actions.add_argument('--compare-email-workspace-migration', type=Path, metavar='BACKUP')
    parser.add_argument('--allow-new-sessions', action='store_true',
                        help='Allow appended login sessions in an Operations migration comparison')
    args = parser.parse_args()

    with closing(connect(DATABASE)) as source:
        source.execute('BEGIN')
        current = manifest(source)
        if args.backup:
            with args.backup.open('xb'):
                pass
            with closing(sqlite3.connect(args.backup)) as backup:
                source.backup(backup)
                if backup.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise SystemExit('Backup integrity check failed')
                if manifest(backup) != current:
                    raise SystemExit('Backup does not match the consistent source snapshot')
            with args.baseline.open('x', encoding='utf-8') as out:
                json.dump(current, out, indent=2)
            print(f"Verified backup and snapshot of {len(current['tables'])} tables")
        elif args.compare_research_inserts:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            compare_research_inserts(source, current, baseline, args.compare_research_inserts)
        elif args.compare_operations_migration:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            with closing(connect(args.compare_operations_migration)) as backup:
                if json.loads(json.dumps(manifest(backup))) != baseline:
                    raise SystemExit('Backup differs from the verified baseline')
                query = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
                baseline_schema = backup.execute(query).fetchall()
                live_schema = source.execute(query).fetchall()
                additions = set(live_schema) - set(baseline_schema)
                expected = {('table', name) for name in OPERATIONS_TABLES} | {('index', name) for name in OPERATIONS_INDEXES}
                if set(baseline_schema) - set(live_schema) or {(kind, name) for kind, name, _ in additions} != expected:
                    raise SystemExit('Unexpected schema differences')
                old_sessions = Counter(encode(row) for row in backup.execute('SELECT * FROM sessions'))
                live_sessions = Counter(encode(row) for row in source.execute('SELECT * FROM sessions'))
            changed = [name for name, value in baseline['tables'].items() if current['tables'].get(name) != value]
            if args.allow_new_sessions and 'sessions' in changed and not (old_sessions - live_sessions):
                changed.remove('sessions')
                print(f'Original login sessions preserved. {sum((live_sessions - old_sessions).values())} new sessions present.')
            if changed or any(current['tables'][name]['count'] for name in OPERATIONS_TABLES):
                raise SystemExit(f'Unexpected row changes. Existing tables changed: {changed}')
            if source.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or source.execute('PRAGMA foreign_key_check').fetchone():
                raise SystemExit('Canonical database integrity or foreign key check failed')
            print(f"Preserved all {len(baseline['tables'])} original tables. Four empty Operations tables and three indexes added.")
        elif args.compare_email_workspace_migration:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            with closing(connect(args.compare_email_workspace_migration)) as backup:
                if json.loads(json.dumps(manifest(backup))) != baseline:
                    raise SystemExit('Backup differs from the verified baseline')
                query = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
                baseline_schema = backup.execute(query).fetchall()
                live_schema = source.execute(query).fetchall()
                additions = set(live_schema) - set(baseline_schema)
                expected = ({('table', name) for name in EMAIL_WORKSPACE_TABLES} |
                            {('index', name) for name in EMAIL_WORKSPACE_INDEXES})
                if set(baseline_schema) - set(live_schema) or {(kind, name) for kind, name, _ in additions} != expected:
                    raise SystemExit('Unexpected Email workspace schema differences')
            changed = [name for name, value in baseline['tables'].items() if current['tables'].get(name) != value]
            if changed or any(current['tables'][name]['count'] for name in EMAIL_WORKSPACE_TABLES):
                raise SystemExit(f'Unexpected row changes. Existing tables changed: {changed}')
            if source.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or source.execute('PRAGMA foreign_key_check').fetchone():
                raise SystemExit('Canonical database integrity or foreign key check failed')
            print(f"Preserved all {len(baseline['tables'])} original tables. Two empty Email workspace tables and one index added.")
        else:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            changed = sorted(name for name in current['tables'].keys() | baseline['tables'].keys()
                             if current['tables'].get(name) != baseline['tables'].get(name))
            if json.loads(json.dumps(current)) != baseline:
                raise SystemExit(f'Integrity comparison failed. Changed tables: {changed}')
            print(f"All {len(current['tables'])} tables, schedules, key IDs and schema match")


if __name__ == '__main__':
    main()
