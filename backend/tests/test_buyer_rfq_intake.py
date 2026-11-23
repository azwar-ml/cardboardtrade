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
