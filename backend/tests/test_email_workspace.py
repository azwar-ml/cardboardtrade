import json

import pytest
from fastapi.testclient import TestClient

from buyer_foundation.storage import migrate as migrate_buyer_foundation
from agents.buyer_rfq.storage import migrate as migrate_buyer_rfq
from agents.supplier_discovery.storage import connection
from agents.supplier_stock_monitor import email_workspace, storage
from main import app
from test_discovery import database
from test_stock_monitor import client, inbound, request, stock


@pytest.fixture
def workspace(stock):
    migrate_buyer_foundation(connection)
    migrate_buyer_rfq(connection)
    email_workspace.migrate()
    return stock


def test_workspace_requires_auth_and_reports_safe_health(workspace, monkeypatch):
    monkeypatch.setenv("CARDBOARD_DISABLE_PROVIDERS", "1")
    monkeypatch.setenv("RESEND_API_KEY", "re_PRIVATE_TEST")
    monkeypatch.setenv("STOCK_WEBHOOK_SECRET", "whsec_PRIVATE_TEST")
    response = TestClient(app).get("/api/v1/stock/email-workspace/overview")
    assert response.status_code == 401
    data = client().get("/api/v1/stock/email-workspace/overview").json()
    assert data["health"]["resend_key"] == "Not configured"
    assert data["health"]["webhook_secret"] == "Configured"
    assert "PRIVATE" not in json.dumps(data)
    assert data["health"]["live_send"] == "Disabled"


def test_inbox_search_read_classify_draft_and_rfq_handoff_are_durable(workspace):
    req = request()
    message = inbound(req["id"], "RFQ: Please quote 500 corrugated cardboard boxes for Lahore.")
    root = "/api/v1/stock/email-workspace"
    api = client()
    listing = api.get(root + "/messages", params={"direction": "incoming", "q": "cardboard"}).json()
    assert listing["total"] == 1 and listing["items"][0]["is_read"] is False
    identity = message["id"]
    assert api.post(f"{root}/messages/{identity}/read", json={"is_read": True}).json()["is_read"]
    classification = api.post(f"{root}/messages/{identity}/classify").json()
    assert classification["classification"] == "Buyer RFQ" and not classification["ai_used"]
    draft = api.post(f"{root}/messages/{identity}/draft", json={"action": "reply"}).json()
    assert draft["recipients"][0]["email_address"] == "supplier@fixture.invalid"
    assert draft["status"] == "Draft" and draft["related_business_entity"] == f"email:{identity}"
    first = api.post(f"{root}/messages/{identity}/rfq")
    assert first.status_code == 200, first.text
    result = first.json()
    second = api.post(f"{root}/messages/{identity}/rfq").json()
    assert second["rfq_id"] == result["rfq_id"] and result["review_required"]
    with connection() as conn:
        rfq = conn.execute("SELECT * FROM buyer_rfqs WHERE id=?", (result["rfq_id"],)).fetchone()
        extraction = conn.execute("SELECT * FROM buyer_rfq_extractions WHERE rfq_id=?", (result["rfq_id"],)).fetchone()
        parsed = json.loads(extraction["draft_json"])
        assert rfq["source_type"] == "email" and rfq["source_id"] == f"stock-message:{identity}"
        assert parsed["line_items"][0]["quantity"] == 500
        assert parsed["review_required"] is True
        assert conn.execute("SELECT count(*) FROM email_rfq_processing").fetchone()[0] == 1
    detail = api.get(f"{root}/messages/{identity}").json()
    assert detail["is_read"] and detail["classification"] == "Buyer RFQ"
    assert detail["rfq_id"] == result["rfq_id"]


def test_quarantine_cannot_enter_processing_and_reply_requires_approved_extraction(workspace):
    req = request()
    quarantined = inbound(req["id"], sender="unknown@fixture.invalid", body="RFQ for 100 cartons")
    root = "/api/v1/stock/email-workspace"
    api = client()
    blocked = api.post(f"{root}/messages/{quarantined['id']}/rfq")
    assert blocked.status_code == 409
    assert "quarantined" in blocked.json()["detail"].lower()

    trusted = inbound(req["id"], source_id="trusted-rfq", body="Please quote 100 cartons")
    created = api.post(f"{root}/messages/{trusted['id']}/rfq").json()
    assert api.post(f"{root}/rfqs/{created['rfq_id']}/reply-draft").status_code == 409
    with connection() as conn:
        conn.execute("UPDATE buyer_rfq_extractions SET status='Approved' WHERE rfq_id=?", (created["rfq_id"],))
    reply = api.post(f"{root}/rfqs/{created['rfq_id']}/reply-draft")
    assert reply.status_code == 200
    assert "subject to separate verification" in reply.json()["body_text"]


def test_list_filters_and_pagination_do_not_mutate_messages(workspace):
    req = request(); inbound(req["id"], "General correspondence", source_id="one")
    api = client(); root = "/api/v1/stock/email-workspace"
    before = None
    with storage.connection() as conn:
        before = [tuple(row) for row in conn.execute("SELECT * FROM stock_messages ORDER BY id")]
    response = api.get(root + "/messages", params={"sort": "oldest", "page_size": 1, "unread": True})
    assert response.status_code == 200 and response.json()["page_size"] == 1
    with storage.connection() as conn:
        assert [tuple(row) for row in conn.execute("SELECT * FROM stock_messages ORDER BY id")] == before


def test_inbox_optional_filters_accept_empty_values(workspace):
    api = client()
    root = "/api/v1/stock/email-workspace"
    response = api.get(root + "/messages", params={
        "direction": "incoming", "q": "", "status": "", "classification": "",
        "sort": "newest", "unread": "", "date_from": "", "date_to": "",
        "page": 1, "page_size": 20,
    })
    assert response.status_code == 200
    assert api.get(root + "/messages", params={"unread": "invalid"}).status_code == 422


def test_inbox_reconcile_is_duplicate_safe_and_attachment_retrieval_is_explicit(workspace, monkeypatch):
    monkeypatch.setenv("STOCK_INBOUND_AUTHORIZED", "true")
    monkeypatch.setenv("STOCK_WEBHOOK_SECRET", "fixture")
    monkeypatch.setattr(email_workspace.mail.ResendInbound, "receive", lambda self, event: {
        "source_id": "resend:qa-reconcile-1",
        "sender": "supplier@fixture.invalid",
        "recipient": "stock@cardboardpackage.com",
        "subject": "Reconciled inquiry",
        "body": "Please quote 25 cartons",
        "authenticated": True,
    })
    monkeypatch.setattr(email_workspace.attachments, "retrieve", lambda message_id, actor=None: {
        "status": "Stored", "count": 0, "added": 0,
    })
    api = client()
    root = "/api/v1/stock/email-workspace"
    first = api.post(root + "/messages/reconcile", json={"email_id": "qa-reconcile-1"})
    assert first.status_code == 200
    first_id = first.json()["id"]
    second = api.post(root + "/messages/reconcile", json={"email_id": "qa-reconcile-1"})
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["id"] == first_id
