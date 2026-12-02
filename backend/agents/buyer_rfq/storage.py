from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4

from agents.supplier_discovery.storage import database_path, now
from .extraction import MAX_FILE_BYTES, attachment_hash, extract_attachment, validate_attachment

SCHEMA = Path(__file__).with_name("schema.sql")


def migrate(connection_factory) -> None:
    with connection_factory() as conn:
        import sqlite3
        statement = ''
        for line in SCHEMA.read_text(encoding='utf-8').splitlines():
            statement += line + '\n'
            if sqlite3.complete_statement(statement):
                conn.execute(statement)
                statement = ''


def _hash(source_id: str, message: str, attachments: Any) -> str:
    payload = json.dumps([message, attachments], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def recover(connection_factory):
    from .review import event
    with connection_factory() as c:
        for row in c.execute("SELECT rfq_id FROM buyer_rfq_workflow WHERE state='Extracting'").fetchall():
            c.execute("UPDATE buyer_rfq_workflow SET state='Needs Review',version=version+1 WHERE rfq_id=?",(row['rfq_id'],))
            c.execute("UPDATE buyer_rfqs SET extraction_status='Failed' WHERE id=?",(row['rfq_id'],))
            event(c,row['rfq_id'],'rfq.extraction_interrupted',None,{'reason':'Service restarted; source retained; Admin retry required'})


def intake_enquiry(connection_factory, enquiry: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
    """Create or return the durable RFQ envelope for an existing enquiry.

    This deliberately does not extract requirements, classify intent, match inventory,
    contact the buyer, or alter the source enquiry.
    """
    source_id = str(enquiry["id"])
    attachments = enquiry.get("attachments", [])
    if isinstance(attachments, str):
        attachments = json.loads(attachments or "[]")
    content_hash = _hash(source_id, str(enquiry.get("message") or ""), attachments)
    stamp = now()
    with connection_factory() as conn:
        rfq_id = "RFQ-" + uuid4().hex[:16].upper()
        # INSERT OR IGNORE, then read: two requests for the same enquiry cannot both insert or crash.
        created = conn.execute("""INSERT OR IGNORE INTO buyer_rfqs
          (id,source_type,source_id,buyer_company,buyer_email,country,city,subject,raw_message,attachments,content_hash,status,extraction_status,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            rfq_id, str(enquiry.get("source_type") or "website_enquiry"), source_id, str(enquiry.get("company") or ""),
            str(enquiry.get("email") or ""), str(enquiry.get("country") or ""),
            str(enquiry.get("city") or ""), str(enquiry.get("subject") or ""),
            str(enquiry.get("message") or ""), json.dumps(attachments), content_hash,
            "Received", "Not Started", stamp, stamp))
        if created.rowcount:
            conn.execute("INSERT INTO buyer_rfq_events(rfq_id,event_type,actor_id,detail,created_at) VALUES(?,?,?,?,?)",
                         (rfq_id, "rfq.received", actor_id, json.dumps({"source_id": source_id}), stamp))
        return dict(conn.execute("SELECT * FROM buyer_rfqs WHERE source_id=?", (source_id,)).fetchone())


def list_rfqs(connection_factory, status: Optional[str] = None):
    with connection_factory() as conn:
        if status:
            rows = conn.execute("SELECT * FROM buyer_rfqs WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM buyer_rfqs ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]


def extract_and_persist(connection_factory, rfq_id: str, attachment_name: str, content: bytes) -> Dict[str, Any]:
    result = extract_attachment(attachment_name, content)
    stamp = now()
    draft = result["draft"].model_dump_json() if hasattr(result["draft"], "model_dump_json") else result["draft"].json()
    with connection_factory() as conn:
        rfq = conn.execute("SELECT id FROM buyer_rfqs WHERE id=?", (rfq_id,)).fetchone()
        if not rfq:
            raise ValueError("RFQ does not exist")
        existing = conn.execute("SELECT * FROM buyer_rfq_extractions WHERE rfq_id=? AND attachment_hash=?",
                                (rfq_id, result["sha256"])).fetchone()
        if existing:
            return dict(existing)
        cur = conn.execute("""INSERT INTO buyer_rfq_extractions
          (rfq_id,attachment_name,attachment_hash,parser,status,draft_json,warnings,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?)""", (rfq_id, attachment_name, result["sha256"], result["draft"].parser,
          "Review Required", draft, json.dumps(result["warnings"]), stamp, stamp))
        conn.execute("UPDATE buyer_rfqs SET extraction_status='Completed',updated_at=? WHERE id=?", (stamp, rfq_id))
        conn.execute("INSERT INTO buyer_rfq_events(rfq_id,event_type,detail,created_at) VALUES(?,?,?,?)",
                     (rfq_id, "rfq.extraction_completed", json.dumps({"attachment": attachment_name, "sha256": result["sha256"]}), stamp))
        return dict(conn.execute("SELECT * FROM buyer_rfq_extractions WHERE id=?", (cur.lastrowid,)).fetchone())


def _enquiry_file(relative: Any) -> Optional[Path]:
    """Resolve an enquiry attachment path (like 'enquiries/CP-1/spec.csv') inside data/files/enquiries only."""
    if not isinstance(relative, str) or not relative.startswith("enquiries/"):
        return None
    root = (database_path().parent / "files" / "enquiries").resolve()
    try:
        target = (database_path().parent / "files" / relative).resolve()
        target.relative_to(root)
    except (ValueError, OSError):
        return None
    return target if target.is_file() else None


def auto_extract_enquiry(connection_factory, rfq: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
    """Run the normal upload extraction on an enquiry's stored attachments, then return the fresh RFQ row.

    Same path as a manual upload: the file is copied to secure storage, the extraction is saved for human review,
    and the RFQ moves to Needs Review. It does nothing if the RFQ already has extractions or has left 'Received'.
    A problem with one file is logged on the RFQ and never stops the RFQ being created.
    """
    from .review import event, transition, workflow
    rfq_id = rfq["id"]
    try:
        names = json.loads(rfq.get("attachments") or "[]")
    except ValueError:
        names = []
    with connection_factory() as c:
        if c.execute("SELECT 1 FROM buyer_rfq_extractions WHERE rfq_id=?", (rfq_id,)).fetchone() or workflow(c, rfq_id)["state"] != "Received":
            return rfq
    for relative in names if isinstance(names, list) else []:
        path = _enquiry_file(relative)
        problem = None
        try:
            if path is None:
                problem = "Attachment file not found in secure storage"
            elif path.stat().st_size > MAX_FILE_BYTES:
                problem = "Attachment exceeds the 10 MB limit"
            else:
                content = path.read_bytes()
                kind = validate_attachment(path.name, content)
                digest = attachment_hash(content)
                with connection_factory() as c:
                    c.execute("BEGIN IMMEDIATE")
                    transition(c, rfq_id, "Extracting", workflow(c, rfq_id)["version"], actor_id)
                directory = database_path().parent / "files" / "rfqs"
                directory.mkdir(parents=True, exist_ok=True)
                target = directory / (digest + "." + kind)
                if not target.exists():
                    target.write_bytes(content)
                try:
                    extract_and_persist(connection_factory, rfq_id, re.sub(r"[^A-Za-z0-9._ -]", "_", path.name)[:180], content)
                except Exception:
                    problem = "Parsing failed; original retained for review"
                    with connection_factory() as c:
                        c.execute("UPDATE buyer_rfqs SET extraction_status='Failed' WHERE id=?", (rfq_id,))
                finally:
                    with connection_factory() as c:
                        state = workflow(c, rfq_id)
                        if state["state"] == "Extracting":
                            transition(c, rfq_id, "Needs Review", state["version"], actor_id, continuation=True)
        except Exception as exc:  # ValueError from the file check, or a blocked transition: record it and carry on
            problem = problem or str(getattr(exc, "detail", exc))
        if problem:
            with connection_factory() as c:
                event(c, rfq_id, "rfq.auto_extraction_skipped", actor_id, {"attachment": str(relative)[:200], "reason": problem})
    with connection_factory() as c:
        return dict(c.execute("SELECT * FROM buyer_rfqs WHERE id=?", (rfq_id,)).fetchone())
