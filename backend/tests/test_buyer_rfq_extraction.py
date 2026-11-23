import io
import sqlite3

from openpyxl import Workbook
import pytest

from agents.buyer_rfq.storage import extract_and_persist, intake_enquiry, migrate
from agents.buyer_rfq.extraction import extract_attachment


def _factory(conn):
    class Ctx:
        def __enter__(self): return conn
        def __exit__(self, typ, value, tb): conn.commit() if not typ else conn.rollback()
    return lambda: Ctx()


def test_csv_multiline_extraction_and_duplicate_hash():
    content = b"Product,Material,GSM,Quantity,Unit\nBox,Paper,350,1000,pcs\nBag,Kraft,120,500,pcs\n"
    result = extract_attachment("request.csv", content)
    assert result["kind"] == "csv"
    assert len(result["draft"].line_items) == 2
    assert result["draft"].line_items[0].quantity == 1000
    assert result["draft"].line_items[0].evidence[0].location == "worksheet=CSV, row=2, header_row=1"


def test_xlsx_and_invalid_files():
    book = Workbook()
    sheet = book.active
    sheet.append(["Product", "Quantity", "Unit"])
    sheet.append(["Carton", 20, "pcs"])
    stream = io.BytesIO(); book.save(stream)
    result = extract_attachment("request.xlsx", stream.getvalue())
    assert result["draft"].line_items[0].product_name == "Carton"
    with pytest.raises(ValueError): extract_attachment("request.xlsx", b"not a workbook")


def test_reviewable_persistence_is_idempotent_and_keeps_missing_fields():
    conn = sqlite3.connect(":memory:"); conn.row_factory = sqlite3.Row
    factory = _factory(conn); migrate(factory)
    rfq = intake_enquiry(factory, {"id":"E-1", "company":"Buyer", "email":"b@example.com", "message":"See file", "attachments":[]})
    content = b"Product,Material\nCarton,Kraft\n"
    first = extract_and_persist(factory, rfq["id"], "rfq.csv", content)
    second = extract_and_persist(factory, rfq["id"], "rfq.csv", content)
    assert first["id"] == second["id"]
    assert first["status"] == "Review Required"
    assert 'quantity' in __import__('json').loads(first["draft_json"])["missing_fields"]
    assert conn.execute("SELECT count(*) FROM buyer_rfq_extractions").fetchone()[0] == 1
