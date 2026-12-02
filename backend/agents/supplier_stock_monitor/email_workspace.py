"""Unified Email Operations and RFQ workspace over the existing durable services."""
from __future__ import annotations

import hashlib
import json
import re
import asyncio
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from agents.buyer_rfq.extraction import RFQExtractionDraft
from agents.buyer_rfq.storage import extract_and_persist, intake_enquiry
from agents.supplier_discovery.api import admin
from buyer_foundation.contracts import Evidence, RFQLineItem

from . import attachments, communications, drafts, extraction, mail
from .models import Incoming
from .storage import audit, connection, decoded, folder, now, required


router = APIRouter(prefix="/api/v1/stock/email-workspace", dependencies=[Depends(admin)])

SCHEMA = """
CREATE TABLE IF NOT EXISTS email_message_state(
 message_id INTEGER PRIMARY KEY REFERENCES stock_messages(id), is_read INTEGER NOT NULL DEFAULT 0,
 classification TEXT, classifier_version TEXT, classified_by INTEGER REFERENCES users(id),
 classified_at TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS email_rfq_processing(
 id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL UNIQUE REFERENCES stock_messages(id),
 rfq_id TEXT UNIQUE REFERENCES buyer_rfqs(id), status TEXT NOT NULL, stage TEXT NOT NULL,
 error TEXT, actor_id INTEGER REFERENCES users(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS email_rfq_processing_status ON email_rfq_processing(status,updated_at);
"""

CLASSIFIER_VERSION = "email-rules-v1"
CLASSIFICATIONS = (
    "Buyer RFQ", "Supplier quotation", "Stock availability update", "Product catalog",
    "Order inquiry", "General correspondence", "Unknown", "Requires human review",
)


def migrate():
    with connection() as conn:
        conn.executescript(SCHEMA)


def _json(value, default):
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


def _classification(subject: str, body: str) -> tuple[str, list[str]]:
    text = (subject + "\n" + body).casefold()
    rules = (
        ("Buyer RFQ", (r"\brfq\b", r"request for quotation", r"please quote", r"quotation request")),
        ("Supplier quotation", (r"our quotation", r"quoted price", r"price offer")),
        ("Stock availability update", (r"stock availability", r"available stock", r"stock list")),
        ("Product catalog", (r"catalog(?:ue)?", r"product list", r"brochure")),
        ("Order inquiry", (r"purchase order", r"order inquiry", r"place an order")),
    )
    for label, patterns in rules:
        matches = [pattern for pattern in patterns if re.search(pattern, text)]
        if matches:
            return label, matches
    return "Requires human review", []


def _message_row(conn, message_id: int):
    row = conn.execute("""SELECT m.*,COALESCE(s.is_read,0) is_read,s.classification,
        s.classifier_version,s.classified_at,p.rfq_id,p.status rfq_status,p.stage rfq_stage,
        p.error rfq_error FROM stock_messages m
        LEFT JOIN email_message_state s ON s.message_id=m.id
        LEFT JOIN email_rfq_processing p ON p.message_id=m.id WHERE m.id=?""", (message_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Email message not found")
    return row


def _summary(row):
    result = {key: row[key] for key in (
        "id", "direction", "sender", "recipient", "subject", "status", "created_at", "sent_at",
        "provider_id", "request_id", "source_id", "is_read", "classification", "classifier_version",
        "classified_at", "rfq_id", "rfq_status", "rfq_stage", "rfq_error",
    )}
    result["is_read"] = bool(result["is_read"])
    return result


@router.get("/overview")
def overview():
    with connection() as conn:
        conn.execute("BEGIN")
        counts = dict(conn.execute("""SELECT
          count(*) FILTER (WHERE direction='incoming') incoming,
          count(*) FILTER (WHERE direction='incoming' AND COALESCE(s.is_read,0)=0) unread,
          count(*) FILTER (WHERE direction='outgoing') stock_outgoing,
          count(*) FILTER (WHERE m.status='Delivered') stock_delivered,
          count(*) FILTER (WHERE m.status='Quarantined') quarantined,
          count(*) FILTER (WHERE m.status IN ('Failed','Delivery Failed','Bounced','Dispatch Uncertain')) stock_failed
          FROM stock_messages m LEFT JOIN email_message_state s ON s.message_id=m.id""").fetchone())
        approvals = dict(conn.execute("""SELECT
          count(*) FILTER (WHERE status='Pending Approval') pending_approval,
          count(*) FILTER (WHERE status IN ('Failed','Submission Outcome Unknown')) failed,
          count(*) FILTER (WHERE status='Provider Accepted') accepted FROM email_approvals""").fetchone())
        delivery = dict(conn.execute("""SELECT
          count(DISTINCT provider_id) FILTER (WHERE kind='email.delivered') delivered,
          count(DISTINCT provider_id) FILTER (WHERE kind IN ('email.failed','email.bounced','email.complained')) failed
          FROM stock_delivery_events""").fetchone())
        rfq = dict(conn.execute("""SELECT
          count(*) FILTER (WHERE extraction_status IN ('Not Started','Queued')) pending_extraction,
          count(*) FILTER (WHERE COALESCE(w.state,'Received') IN ('Needs Review','Under Review')) awaiting_review
          FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id""").fetchone())
        last_inbound = conn.execute("SELECT created_at FROM stock_messages WHERE direction='incoming' ORDER BY created_at DESC LIMIT 1").fetchone()
        last_outbound = conn.execute("SELECT submitted_at FROM email_send_attempts WHERE provider_id IS NOT NULL ORDER BY submitted_at DESC LIMIT 1").fetchone()
        last_delivery = conn.execute("SELECT created_at,kind FROM stock_delivery_events ORDER BY created_at DESC LIMIT 1").fetchone()
        last_error = conn.execute("""SELECT created_at,action,detail FROM stock_audit
          WHERE lower(action) LIKE '%failed%' OR lower(detail) LIKE '%error%' ORDER BY id DESC LIMIT 1""").fetchone()
        activity = [dict(row) for row in conn.execute("""SELECT id,actor,action,message_id,detail,created_at
          FROM stock_audit ORDER BY id DESC LIMIT 30""")]
    cfg = mail.config()
    return {
        "counts": {
            "incoming": counts["incoming"], "unread": counts["unread"],
            "outgoing": counts["stock_outgoing"] + approvals["accepted"],
            "delivered": max(counts["stock_delivered"], delivery["delivered"]),
            "pending_approval": approvals["pending_approval"], "quarantined": counts["quarantined"],
            "failed_or_bounced": counts["stock_failed"] + max(approvals["failed"], delivery["failed"]),
            **rfq,
        },
        "health": {
            "resend_key": "Configured" if cfg["key_configured"] else "Not configured",
            "sender_domain": "Verified" if cfg["domain_verified"] else "Not verified",
            "authorized_sender": cfg["from"],
            "webhook_secret": "Configured" if cfg["webhook_configured"] else "Not configured",
            "inbound": "Enabled" if cfg["inbound_enabled"] else "Disabled",
            "live_send": "Enabled" if cfg["live_ready"] else "Disabled",
            "last_inbound": last_inbound[0] if last_inbound else None,
            "last_outbound": last_outbound[0] if last_outbound else None,
            "last_delivery": dict(last_delivery) if last_delivery else None,
            "last_error": dict(last_error) if last_error else None,
            "ai_processing": "Operator triggered deterministic processing",
        },
        "activity": [{**entry, "detail": _json(entry["detail"], {})} for entry in activity],
    }


@router.get("/messages")
def messages(
    q: str = Query("", max_length=200), direction: Optional[Literal["incoming", "outgoing"]] = None,
    status: str = Query("", max_length=80), classification: str = Query("", max_length=80),
    unread: str = Query("", max_length=5), date_from: Optional[str] = None, date_to: Optional[str] = None,
    sort: Literal["newest", "oldest", "sender", "subject"] = "newest",
    page: int = Query(1, ge=1, le=100000), page_size: int = Query(20, ge=1, le=100),
):
    unread_state: Optional[bool] = None
    if unread:
        if unread not in ("true", "false"):
            raise HTTPException(422, "Invalid unread filter")
        unread_state = unread == "true"
    where = ["1=1"]
    args: list[object] = []
    if q:
        where.append("(m.sender LIKE ? OR m.recipient LIKE ? OR m.subject LIKE ? OR m.source_id LIKE ? OR m.provider_id LIKE ? OR m.body LIKE ?)")
        args.extend([f"%{q}%"] * 6)
    for clause, value in (("m.direction=?", direction), ("m.status=?", status), ("s.classification=?", classification)):
        if value:
            where.append(clause); args.append(value)
    if unread_state is not None:
        where.append("COALESCE(s.is_read,0)=?"); args.append(0 if unread_state else 1)
    if date_from:
        where.append("m.created_at>=?"); args.append(date_from)
    if date_to:
        where.append("m.created_at<=?"); args.append(date_to)
    order = {"newest": "m.created_at DESC,m.id DESC", "oldest": "m.created_at,m.id",
             "sender": "m.sender COLLATE NOCASE,m.created_at DESC", "subject": "m.subject COLLATE NOCASE,m.created_at DESC"}[sort]
    base = """ FROM stock_messages m LEFT JOIN email_message_state s ON s.message_id=m.id
      LEFT JOIN email_rfq_processing p ON p.message_id=m.id WHERE """ + " AND ".join(where)
    with connection() as conn:
        total = conn.execute("SELECT count(*)" + base, args).fetchone()[0]
        rows = conn.execute("""SELECT m.*,COALESCE(s.is_read,0) is_read,s.classification,s.classifier_version,
          s.classified_at,p.rfq_id,p.status rfq_status,p.stage rfq_stage,p.error rfq_error""" + base +
          " ORDER BY " + order + " LIMIT ? OFFSET ?", args + [page_size, (page - 1) * page_size]).fetchall()
        result = []
        for row in rows:
            item = _summary(row)
            item["attachment_count"] = conn.execute("SELECT count(*) FROM stock_attachments WHERE message_id=?", (row["id"],)).fetchone()[0]
            item["quarantine_reason"] = None
            if row["status"] == "Quarantined":
                evidence = conn.execute("SELECT detail FROM stock_audit WHERE message_id=? AND action='Authenticated inbound' ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
                detail = _json(evidence[0], {}) if evidence else {}
                item["quarantine_reason"] = detail.get("reason") or detail.get("correlation")
            result.append(item)
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@router.get("/messages/{message_id}")
def message_detail(message_id: int):
    with connection() as conn:
        row = _message_row(conn, message_id)
        result = _summary(row)
        result.update({
            "body_text": extraction.clean_text(row["body"], row["html"]),
            "reply_to_id": row["reply_to_id"], "references_header": row["references_header"],
            "attachments": [decoded(item) for item in conn.execute("SELECT * FROM stock_attachments WHERE message_id=? ORDER BY id", (message_id,))],
            "audit": [dict(item) for item in conn.execute("SELECT id,actor,action,detail,created_at FROM stock_audit WHERE message_id=? ORDER BY id DESC", (message_id,))],
        })
        if row["request_id"]:
            result["conversation"] = [_summary({**dict(item), "is_read": 1, "classification": None,
                "classifier_version": None, "classified_at": None, "rfq_id": None, "rfq_status": None,
                "rfq_stage": None, "rfq_error": None}) for item in conn.execute(
                "SELECT * FROM stock_messages WHERE request_id=? ORDER BY created_at,id", (row["request_id"],))]
        else:
            result["conversation"] = [_summary(row)]
        return result


class ReconcileInbound(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9-]+$")


@router.post("/messages/reconcile")
async def reconcile_inbound(payload: ReconcileInbound, user=Depends(admin)):
    source_id = "resend:" + payload.email_id
    with connection() as conn:
        existing = conn.execute(
            "SELECT id,status FROM stock_messages WHERE source_id=? AND direction='incoming'",
            (source_id,),
        ).fetchone()
        if existing:
            return {"duplicate": True, "id": existing["id"], "status": existing["status"], "attachments": {"status": "Existing"}}
    if not mail.config()["inbound_enabled"]:
        raise HTTPException(503, "Live inbound integration is disabled")
    try:
        received = await asyncio.to_thread(
            mail.ResendInbound().receive,
            {"data": {"email_id": payload.email_id}},
        )
        payload_model = Incoming.model_validate(received)
    except mail.ProviderError as exc:
        raise HTTPException(503, str(exc))
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id,status FROM stock_messages WHERE source_id=? AND direction='incoming'",
            (source_id,),
        ).fetchone()
        if existing:
            return {"duplicate": True, "id": existing["id"], "status": existing["status"], "attachments": {"status": "Existing"}}
        result = communications.ingest(conn, payload_model, user["id"], False)
        if result["status"] == "Received" and not result["duplicate"]:
            conn.execute(
                "UPDATE stock_messages SET error=? WHERE id=?",
                (attachments.FAILURE_PREFIX + "pending; retrieve before processing", result["id"]),
            )
    if result["status"] == "Received" and not result["duplicate"]:
        attachment_result = await asyncio.to_thread(attachments.retrieve, result["id"], user["id"])
        result["attachments"] = attachment_result
    return result


class ReadState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_read: bool


@router.post("/messages/{message_id}/read")
def mark_read(message_id: int, payload: ReadState, user=Depends(admin)):
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE"); message = required(conn, "stock_messages", message_id)
        conn.execute("""INSERT INTO email_message_state(message_id,is_read,updated_at) VALUES(?,?,?)
          ON CONFLICT(message_id) DO UPDATE SET is_read=excluded.is_read,updated_at=excluded.updated_at""",
          (message_id, int(payload.is_read), now()))
        audit(conn, user["id"], "Email marked " + ("read" if payload.is_read else "unread"), {}, message["request_id"], message_id)
    return {"id": message_id, "is_read": payload.is_read}


@router.post("/messages/{message_id}/classify")
def classify(message_id: int, user=Depends(admin)):
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE"); message = required(conn, "stock_messages", message_id)
        label, rules = _classification(message["subject"], extraction.clean_text(message["body"], message["html"]))
        conn.execute("""INSERT INTO email_message_state(message_id,is_read,classification,classifier_version,classified_by,classified_at,updated_at)
          VALUES(?,0,?,?,?,?,?) ON CONFLICT(message_id) DO UPDATE SET classification=excluded.classification,
          classifier_version=excluded.classifier_version,classified_by=excluded.classified_by,
          classified_at=excluded.classified_at,updated_at=excluded.updated_at""",
          (message_id, label, CLASSIFIER_VERSION, user["id"], now(), now()))
        audit(conn, user["id"], "Email classified", {"classification": label, "rule_version": CLASSIFIER_VERSION, "rules": rules}, message["request_id"], message_id)
    return {"classification": label, "rule_version": CLASSIFIER_VERSION, "matched_rules": rules, "ai_used": False}


class DraftFromMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["reply", "reply_all", "forward"]
    forward_to: Optional[str] = Field(None, max_length=320)


@router.post("/messages/{message_id}/draft")
def create_message_draft(message_id: int, payload: DraftFromMessage, user=Depends(admin)):
    with connection() as conn:
        message = required(conn, "stock_messages", message_id)
    if payload.action == "forward" and not payload.forward_to:
        raise HTTPException(422, "Enter a forwarding recipient")
    recipient = payload.forward_to if payload.action == "forward" else message["sender"]
    prefix = "Fwd: " if payload.action == "forward" else "Re: "
    subject = message["subject"] if message["subject"].lower().startswith(prefix.lower()) else prefix + message["subject"]
    quoted = extraction.clean_text(message["body"], message["html"])
    body = "\n\n--- Original message ---\nFrom: " + message["sender"] + "\nSubject: " + message["subject"] + "\n\n" + quoted[:20000]
    record = drafts.save(drafts.Draft(sender=mail.config()["from"], subject=subject, body_text=body,
        recipients=[drafts.Recipient(recipient_type="to", email_address=recipient)],
        related_business_entity=f"email:{message_id}"), user["id"])
    with connection() as conn:
        audit(conn, user["id"], "Email follow-up draft created", {"draft_id": record["id"], "action": payload.action}, message["request_id"], message_id)
    return record


def _body_draft(message) -> RFQExtractionDraft:
    text = extraction.clean_text(message["body"], message["html"]).strip()
    evidence = Evidence(source=f"email:{message['id']}", quote=text[:4000], location="email body", method="deterministic-email-v1")
    quantity = None; unit = None; product = None
    quantity_match = re.search(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\s*(pieces|piece|pcs|boxes|box|cartons|carton|sheets|sheet|kg|tons?|units?)\b", text, re.I)
    if not quantity_match:
        quantity_match = re.search(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\s+[^\n.,;]{1,80}?\b(pieces|piece|pcs|boxes|box|cartons|carton|sheets|sheet|kg|tons?|units?)\b", text, re.I)
    product_match = re.search(r"\b(corrugated[^\n.,;]*|cardboard[^\n.,;]*|carton[^\n.,;]*|paperboard[^\n.,;]*|paper bags?[^\n.,;]*)", text, re.I)
    if quantity_match:
        quantity = float(quantity_match.group(1).replace(",", "")); unit = quantity_match.group(2).lower()
    if product_match:
        product = product_match.group(1).strip()[:500]
    items = [RFQLineItem(product_name=product, quantity=quantity, unit=unit, evidence=[evidence])] if product or quantity else []
    missing = []
    if not items: missing.append("line_items")
    if quantity is None: missing.append("quantity")
    if not product: missing.append("product_name")
    return RFQExtractionDraft(buyer_name=None, line_items=items, missing_fields=missing,
                              evidence=[evidence], parser="deterministic-email-v1", review_required=True)


@router.post("/messages/{message_id}/rfq")
def extract_rfq(message_id: int, user=Depends(admin)):
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE"); message = required(conn, "stock_messages", message_id)
        if message["direction"] != "incoming": raise HTTPException(409, "Only inbound messages can enter RFQ processing")
        if message["status"] == "Quarantined": raise HTTPException(409, "Release and associate the quarantined message before RFQ processing")
        attachments = [dict(row) for row in conn.execute("SELECT * FROM stock_attachments WHERE message_id=? AND status='Stored' ORDER BY id", (message_id,))]
    source_id = f"stock-message:{message_id}"
    rfq = intake_enquiry(connection, {"id": source_id, "source_type": "email", "company": "", "email": message["sender"],
        "subject": message["subject"], "message": extraction.clean_text(message["body"], message["html"]),
        "attachments": [item["name"] for item in attachments]}, user["id"])
    draft = _body_draft(message)
    digest = hashlib.sha256(("email-body:" + (message["source_hash"] or str(message_id))).encode()).hexdigest()
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM buyer_rfq_extractions WHERE rfq_id=? AND attachment_hash=?", (rfq["id"], digest)).fetchone():
            conn.execute("""INSERT INTO buyer_rfq_extractions(rfq_id,attachment_name,attachment_hash,parser,status,draft_json,warnings,created_at,updated_at)
              VALUES(?,?,?,?,? ,?,'[]',?,?)""", (rfq["id"], "email-body.txt", digest, draft.parser, "Review Required", draft.model_dump_json(), now(), now()))
            conn.execute("UPDATE buyer_rfqs SET source_type='email',extraction_status='Completed',status='Needs Review',updated_at=? WHERE id=?", (now(), rfq["id"]))
            conn.execute("INSERT INTO buyer_rfq_events(rfq_id,event_type,actor_id,detail,created_at) VALUES(?,?,?,?,?)",
                         (rfq["id"], "rfq.email_body_extracted", user["id"], json.dumps({"message_id": message_id, "parser": draft.parser}), now()))
        conn.execute("INSERT OR IGNORE INTO buyer_rfq_workflow(rfq_id,state,version) VALUES(?,'Needs Review',1)", (rfq["id"],))
    failures = []
    for item in attachments:
        if item["kind"] not in ("csv", "xlsx", "pdf") or not item["stored_name"]:
            continue
        try:
            data = (folder("attachments") / item["stored_name"]).read_bytes()
            extract_and_persist(connection, rfq["id"], item["name"], data)
        except (OSError, ValueError) as exc:
            failures.append({"attachment_id": item["id"], "reason": str(exc)[:300]})
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        status = "Needs Review" if not failures else "Needs Review"
        conn.execute("""INSERT INTO email_rfq_processing(message_id,rfq_id,status,stage,error,actor_id,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(message_id) DO UPDATE SET rfq_id=excluded.rfq_id,status=excluded.status,
          stage=excluded.stage,error=excluded.error,actor_id=excluded.actor_id,updated_at=excluded.updated_at""",
          (message_id, rfq["id"], status, "Extraction complete; human review required",
           json.dumps(failures) if failures else None, user["id"], now(), now()))
        audit(conn, user["id"], "Inbound email handed to RFQ review", {"rfq_id": rfq["id"], "attachment_failures": failures}, message["request_id"], message_id)
    return {"rfq_id": rfq["id"], "status": status, "review_required": True, "attachment_failures": failures, "ai_used": False}


@router.get("/rfqs")
def rfqs(page: int = Query(1, ge=1), q: str = Query("", max_length=200)):
    with connection() as conn:
        args = [f"%{q}%"] * 4
        where = "WHERE (r.id LIKE ? OR r.buyer_company LIKE ? OR r.buyer_email LIKE ? OR r.subject LIKE ?)"
        rows = conn.execute("""SELECT r.*,COALESCE(w.state,'Received') lifecycle,p.message_id,p.status processing_status,
          (SELECT count(*) FROM buyer_rfq_extractions x WHERE x.rfq_id=r.id) extraction_count
          FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id
          LEFT JOIN email_rfq_processing p ON p.rfq_id=r.id """ + where + " ORDER BY r.created_at DESC LIMIT 20 OFFSET ?", args + [(page - 1) * 20]).fetchall()
        total = conn.execute("SELECT count(*) FROM buyer_rfqs r " + where, args).fetchone()[0]
    return {"items": [dict(row) for row in rows], "total": total, "page": page}


@router.post("/rfqs/{rfq_id}/reply-draft")
def reply_draft(rfq_id: str, user=Depends(admin)):
    with connection() as conn:
        rfq = conn.execute("SELECT * FROM buyer_rfqs WHERE id=?", (rfq_id,)).fetchone()
        if not rfq: raise HTTPException(404, "RFQ not found")
        approved = conn.execute("SELECT * FROM buyer_rfq_extractions WHERE rfq_id=? AND status='Approved' ORDER BY id DESC LIMIT 1", (rfq_id,)).fetchone()
        if not approved: raise HTTPException(409, "Approve reviewed RFQ requirements before generating a reply draft")
        payload = _json(approved["draft_json"], {})
    lines = ["Thank you for your request for quotation.", "", "We recorded the following reviewed requirements:"]
    for item in payload.get("line_items", []):
        quantity = " ".join(str(value) for value in (item.get("quantity"), item.get("unit")) if value not in (None, ""))
        lines.append("- " + (item.get("product_name") or "Product specification pending") + ((" — " + quantity) if quantity else ""))
    if payload.get("missing_fields"):
        lines.extend(["", "Please confirm these missing details: " + ", ".join(payload["missing_fields"]) + "."])
    lines.extend(["", "Availability, pricing, and delivery remain subject to separate verification and approval."])
    record = drafts.save(drafts.Draft(sender=mail.config()["from"], subject="Re: " + rfq["subject"], body_text="\n".join(lines),
        recipients=[drafts.Recipient(recipient_type="to", email_address=rfq["buyer_email"])], related_business_entity="rfq:" + rfq_id), user["id"])
    with connection() as conn:
        conn.execute("INSERT INTO buyer_rfq_events(rfq_id,event_type,actor_id,detail,created_at) VALUES(?,?,?,?,?)",
                     (rfq_id, "rfq.reply_draft_created", user["id"], json.dumps({"draft_id": record["id"], "generated": True}), now()))
    return record
