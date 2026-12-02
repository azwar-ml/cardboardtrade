import io
import sqlite3
import zipfile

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


def test_txt_and_docx_are_bounded_deterministic_sources():
    text = b"Product\tMaterial\tQuantity\tUnit\nCarton\tKraft\t250\tpcs\n"
    txt = extract_attachment("request.txt", text)
    assert txt["kind"] == "txt"
    assert txt["draft"].line_items[0].quantity == 250
    assert txt["draft"].evidence[0].quote.startswith("Product")

    document = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
      <w:p><w:r><w:t>RFQ supporting document</w:t></w:r></w:p>
      <w:tbl>
        <w:tr><w:tc><w:p><w:r><w:t>Product</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Quantity</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Unit</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:r><w:t>Mailer</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>400</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>pcs</w:t></w:r></w:p></w:tc></w:tr>
      </w:tbl>
    </w:body></w:document>'''
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)
    docx = extract_attachment("request.docx", stream.getvalue())
    assert docx["kind"] == "docx"
    assert docx["draft"].line_items[0].product_name == "Mailer"
    assert docx["draft"].line_items[0].quantity == 400

    with pytest.raises(ValueError):
        extract_attachment("request.txt", b"text\x00with-nul")
    corrupt = io.BytesIO()
    with zipfile.ZipFile(corrupt, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<broken")
    with pytest.raises(ValueError):
        extract_attachment("request.docx", corrupt.getvalue())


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


@pytest.mark.parametrize(("header", "value", "raw", "parts"), [
    ("Size", "400x300x300 mm", "400 x 300 x 300 mm", (400.0, 300.0, 300.0, "mm")),
    ("Dimensions", "400 × 300 × 300 cm", "400 x 300 x 300 cm", (400.0, 300.0, 300.0, "cm")),
    ("Dims", "400*300*300mm", "400 x 300 x 300 mm", (400.0, 300.0, 300.0, "mm")),
    ("LxWxH", "40.5 x 30 x 20 MM", "40.5 x 30 x 20 mm", (40.5, 30.0, 20.0, "mm")),
    ("Size (mm)", "400x300x300", "400 x 300 x 300 mm", (400.0, 300.0, 300.0, "mm")),
    ("Size", "100 x 200 mm", "100 x 200 mm", (100.0, 200.0, None, "mm")),
])
def test_size_column_is_parsed_into_dimensions(header, value, raw, parts):
    content = f"Product,Quantity,Unit,{header},Material,Notes\nBox,100,pcs,{value},Kraft,none\n".encode()
    item = extract_attachment("request.csv", content)["draft"].line_items[0]
    assert item.dimensions["raw"] == raw
    assert (item.dimensions["length"], item.dimensions["width"], item.dimensions.get("height"), item.dimensions["unit"]) == parts


def test_size_that_cannot_be_read_is_kept_as_raw_text():
    content = b"Product,Quantity,Unit,Size\nBox,100,pcs,medium\n"
    assert extract_attachment("request.csv", content)["draft"].line_items[0].dimensions == {"raw": "medium"}
