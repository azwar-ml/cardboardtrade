import sqlite3

from agents.buyer_rfq.storage import intake_enquiry, list_rfqs, migrate


def factory_for(conn):
    class Ctx:
        def __enter__(self):
            return conn
        def __exit__(self, typ, value, tb):
            if typ:
                conn.rollback()
            else:
                conn.commit()
    return lambda: Ctx()


def test_existing_enquiry_is_intaked_once_and_source_is_preserved():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    factory = factory_for(conn)
    migrate(factory)
    enquiry = {"id": "CP-REAL-1", "company": "Buyer Co", "email": "buyer@example.com",
               "country": "PK", "city": "Lahore", "subject": "RFQ", "message": "Need cartons",
               "attachments": ["enquiries/CP-REAL-1/spec.pdf"]}
    first = intake_enquiry(factory, enquiry)
    second = intake_enquiry(factory, enquiry)
    assert first["id"] == second["id"]
    assert first["source_id"] == "CP-REAL-1"
    assert first["attachments"] == '["enquiries/CP-REAL-1/spec.pdf"]'
    assert first["status"] == "Received"
    assert first["extraction_status"] == "Not Started"
    assert len(list_rfqs(factory)) == 1
    assert conn.execute("SELECT count(*) FROM buyer_rfq_events").fetchone()[0] == 1


class HidesFirstLookup:
    """Connection wrapper that makes the first 'does this enquiry exist?' read come back empty.

    That is what a second request sees when it reads just before the first one commits.
    """
    def __init__(self, conn):
        self.conn, self.hidden, self.wrote = conn, False, False
    def execute(self, sql, *args):
        self.wrote = self.wrote or sql.lstrip().upper().startswith('INSERT')
        if not self.hidden and not self.wrote and 'FROM buyer_rfqs WHERE source_id' in sql:
            self.hidden = True
            return self.conn.execute('SELECT * FROM buyer_rfqs WHERE 0')
        return self.conn.execute(sql, *args)


def test_intake_survives_a_concurrent_insert_of_the_same_enquiry():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    factory = factory_for(conn)
    migrate(factory)
    enquiry = {"id": "CP-RACE-1", "company": "Buyer Co", "email": "buyer@example.com", "message": "Need cartons"}
    first = intake_enquiry(factory, enquiry)
    inner = factory_for(conn)
    class Racing:
        def __enter__(self):
            inner().__enter__()
            return HidesFirstLookup(conn)
        def __exit__(self, *exc):
            return inner().__exit__(*exc)
    racing = Racing
    second = intake_enquiry(racing, enquiry)
    assert second["id"] == first["id"]
    assert conn.execute("SELECT count(*) FROM buyer_rfqs").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM buyer_rfq_events").fetchone()[0] == 1


def test_rfq_content_hash_is_indexed():
    conn = sqlite3.connect(":memory:")
    migrate(factory_for(conn))
    names = {r[1] for r in conn.execute("PRAGMA index_list(buyer_rfqs)")}
    assert any(r[2] == 'content_hash' for n in names for r in conn.execute(f"PRAGMA index_info({n})"))
