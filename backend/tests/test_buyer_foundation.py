import sqlite3
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from buyer_foundation.contracts import BuyerIntent, BuyerLead, MatchCandidate, RFQRecord
from buyer_foundation.events import BuyerEventType, BuyerWorkflowEvent
from buyer_foundation.permissions import BuyerAction, can_perform
from buyer_foundation.prompts import prompt_for
from buyer_foundation.storage import append_event, migrate


@pytest.fixture
def connection_factory(tmp_path):
    path = tmp_path / "buyer-foundation.sqlite"

    def factory():
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    return factory


def test_contracts_are_evidence_first_and_unknown_safe():
    lead = BuyerLead(company_name="Example Foods", missing_information=["public_email"])
    intent = BuyerIntent(category="formal_rfq", missing_fields=["quantity"])
    assert lead.status.value == "pending_review"
    assert intent.review_required is True
    with pytest.raises(ValidationError):
        MatchCandidate(item_id=1, vendor_id=2, compatible=True, score=120)


def test_rfq_requires_valid_source_and_timestamp():
    rfq = RFQRecord(rfq_id="rfq-1", source="enquiry", received_at=datetime.now(timezone.utc))
    assert rfq.status == "received"


def test_permissions_keep_sales_away_from_consequential_actions():
    assert can_perform("sales", BuyerAction.MATCH)
    assert not can_perform("sales", BuyerAction.SEND_COMMUNICATION)
    assert can_perform("admin", BuyerAction.SEND_COMMUNICATION)


def test_prompts_are_versioned_and_untrusted_input_safe():
    prompt = prompt_for("rfq_extraction")
    assert "untrusted content" in prompt
    assert "buyer-foundation-v1" in prompt


def test_event_storage_is_idempotent_and_isolated(connection_factory):
    migrate(connection_factory)
    event = BuyerWorkflowEvent(event_type=BuyerEventType.RFQ_RECEIVED, aggregate_type="rfq", aggregate_id="rfq-1", idempotency_key="k1")
    assert append_event(connection_factory, event) is True
    assert append_event(connection_factory, event) is False
    with connection_factory() as conn:
        assert conn.execute("SELECT count(*) FROM buyer_workflow_events").fetchone()[0] == 1
