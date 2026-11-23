"""Provider-neutral, evidence-first buyer contracts.

These models intentionally describe proposals and observations. They do not
authorize writes, external calls, inventory changes, or communications.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1)
    quote: Optional[str] = None
    location: Optional[str] = None
    observed_at: Optional[datetime] = None
    method: Optional[str] = None


class BuyerCategory(str, Enum):
    FOOD_MANUFACTURER = "food_manufacturer"
    FMCG = "fmcg"
    ECOMMERCE = "ecommerce"
    PHARMACEUTICAL = "pharmaceutical"
    TEXTILE_EXPORTER = "textile_exporter"
    PRINTING = "printing"
    PACKAGING_CONVERTER = "packaging_converter"
    DISTRIBUTOR = "distributor"
    UNKNOWN = "unknown"


class BuyerLeadStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"


class BuyerLead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_name: str = Field(min_length=1)
    website: Optional[HttpUrl] = None
    country: Optional[str] = None
    city: Optional[str] = None
    industry: Optional[str] = None
    category: BuyerCategory = BuyerCategory.UNKNOWN
    product_interest: list[str] = Field(default_factory=list)
    public_email: Optional[str] = None
    public_phone: Optional[str] = None
    missing_information: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    status: BuyerLeadStatus = BuyerLeadStatus.PENDING_REVIEW


class IntentCategory(str, Enum):
    GENERAL_ENQUIRY = "general_enquiry"
    PRODUCT_INFORMATION = "product_information_request"
    STOCK_AVAILABILITY = "stock_availability_enquiry"
    PRICING = "pricing_enquiry"
    SAMPLE = "sample_request"
    FORMAL_RFQ = "formal_rfq"
    PURCHASE_READINESS = "purchase_readiness"
    DELIVERY = "delivery_enquiry"
    NEGOTIATION = "negotiation"
    FOLLOW_UP = "follow_up_required"
    INSUFFICIENT = "insufficient_information"


class BuyingRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(min_length=1)
    value: Any = None
    unit: Optional[str] = None
    evidence: list[Evidence] = Field(default_factory=list)


class BuyerIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    buyer_id: Optional[int] = Field(default=None, ge=1)
    enquiry_id: Optional[str] = None
    category: IntentCategory
    explicitly_stated_requirements: list[BuyingRequirement] = Field(default_factory=list)
    inferred_interests: list[BuyingRequirement] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    urgency: Literal["unknown", "low", "medium", "high"] = "unknown"
    recommended_next_action: Optional[str] = None
    review_required: bool = True
    evidence: list[Evidence] = Field(default_factory=list)


class NormalizedRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    value: Optional[Union[Decimal, str, int, float]] = None
    unit: Optional[str] = None
    source_value: Optional[str] = None
    source_unit: Optional[str] = None
    conversion_note: Optional[str] = None
    evidence: list[Evidence] = Field(default_factory=list)


class MatchCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: int
    vendor_id: int
    compatible: bool
    score: float = Field(ge=0, le=100)
    failed_constraints: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    explanation: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class RFQLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_name: Optional[str] = None
    material: Optional[str] = None
    gsm: Optional[float] = Field(default=None, ge=0)
    dimensions: dict[str, Union[float, str]] = Field(default_factory=dict)
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = None
    delivery_date: Optional[datetime] = None
    evidence: list[Evidence] = Field(default_factory=list)


class RFQRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rfq_id: str
    buyer_id: Optional[int] = Field(default=None, ge=1)
    source: Literal["website", "manual", "email", "enquiry", "upload"]
    received_at: datetime
    subject: Optional[str] = None
    line_items: list[RFQLineItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    status: Literal["received", "processing", "awaiting_review", "approved", "rejected"] = "received"


class WorkflowEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_id: str
    workflow: Literal["buyer_discovery", "buyer_intent", "buyer_matching", "buyer_rfq"]
    idempotency_key: str
    status: Literal["queued", "running", "awaiting_review", "completed", "failed"] = "queued"
    attempt: int = Field(default=0, ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)
