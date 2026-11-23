"""Durable event vocabulary and idempotent event payloads."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class BuyerEventType(str, Enum):
    BUYER_DISCOVERED = "buyer.discovered"
    BUYER_REVIEWED = "buyer.reviewed"
    ENQUIRY_UPDATED = "buyer.enquiry_updated"
    BUYER_REPLY_RECORDED = "buyer.reply_recorded"
    RFQ_RECEIVED = "rfq.received"
    RFQ_UPDATED = "rfq.updated"
    INTENT_UPDATED = "intent.updated"
    MATCH_REQUESTED = "match.requested"
    INVENTORY_CHANGED = "supplier.inventory_changed"
    MATCH_INVALIDATED = "match.invalidated"
    CLARIFICATION_NEEDED = "clarification.needed"
    QUOTATION_DRAFTED = "quotation.drafted"
    QUOTATION_APPROVED = "quotation.approved"


class BuyerWorkflowEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    event_type: BuyerEventType
    aggregate_type: str
    aggregate_id: str
    idempotency_key: str
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    actor_id: Optional[int] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    requires_review: bool = True
