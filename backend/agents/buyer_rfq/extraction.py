"""Safe RFQ attachment parsing and review-draft extraction.

The parser is intentionally deterministic. Gemini is an optional, separately
authorized adapter; this module never calls it implicitly.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.supplier_catalog_intake.parsers import check_file, parse
from buyer_foundation.contracts import Evidence, RFQLineItem
from pydantic import BaseModel, ConfigDict, Field

MAX_FILE_BYTES = 10 * 1024 * 1024


class RFQExtractionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rfq_identifier: Optional[str] = None
    buyer_name: Optional[str] = None
    delivery_location: Optional[str] = None
    required_delivery_date: Optional[str] = None
    currency: Optional[str] = None
    budget: Optional[str] = None
    payment_terms: Optional[str] = None
    special_requirements: List[str] = Field(default_factory=list)
    line_items: List[RFQLineItem] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    parser: str = "supplier_catalog_parser"
    review_required: bool = True


def attachment_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def validate_attachment(name: str, content: bytes) -> str:
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("Attachment exceeds the 10 MB limit")
    return check_file(name, content)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _evidence(name: str, source: Dict[str, Any], quote: str) -> Evidence:
    location = ", ".join(f"{k}={v}" for k, v in source.items() if k in ("page", "worksheet", "row", "header_row") and v is not None)
    return Evidence(source=name, quote=quote[:1000], location=location or None, method="deterministic-parser")


_NUM = r"(\d+(?:\.\d+)?)"
_DIMS = re.compile(r"^\s*" + _NUM + r"\s*[x×*]\s*" + _NUM + r"(?:\s*[x×*]\s*" + _NUM + r")?\s*(mm|cm|inches|inch|in)?\s*$", re.I)
_DIM_HEADERS = ("dimension", "dims", "dim", "size", "lxwxh", "lwh")


def _dimensions(lowered: Dict[str, str]) -> Dict[str, Any]:
    """Read a size column (Size, Dimensions, Dims, LxWxH) such as '400x300x300 mm' into the dimensions dict.

    Keys: raw (always, written as 'A x B x C unit' so matching can read it), plus length, width, height and unit
    when the text is understood. Text we cannot read is kept as raw only.
    """
    for header, value in lowered.items():
        key = re.sub(r"[^a-z]", "", header)
        if not value or not key.startswith(_DIM_HEADERS):
            continue
        match = _DIMS.match(value.replace(",", "."))
        hint = re.search(r"\b(mm|cm|inches|inch|in)\b", header)
        unit = (match.group(4) if match else None) or (hint.group(1) if hint else None)
        if not match or not unit:
            return {"raw": value}
        unit = unit.lower()
        numbers = [float(n) for n in match.groups()[:3] if n is not None]
        out: Dict[str, Any] = {"raw": " x ".join(match.group(i) for i in (1, 2, 3) if match.group(i)) + " " + unit}
        out.update(zip(("length", "width", "height"), numbers))
        out["unit"] = unit
        return out
    return {}


def _row_to_item(row: Dict[str, Any], source: Dict[str, Any], name: str) -> RFQLineItem:
    raw = row.get("raw", row)
    lowered = {str(k).lower(): _text(v) for k, v in raw.items()}
    product = lowered.get("product") or lowered.get("name") or lowered.get("description") or lowered.get("item")
    material = lowered.get("material") or lowered.get("grade")
    gsm_value = lowered.get("gsm") or lowered.get("basis weight")
    quantity_value = lowered.get("quantity") or lowered.get("qty")
    gsm = None
    quantity = None
    try:
        gsm = float(gsm_value.replace(",", "").split()[0]) if gsm_value else None
    except (ValueError, IndexError):
        pass
    try:
        quantity = float(quantity_value.replace(",", "").split()[0]) if quantity_value else None
    except (ValueError, IndexError):
        pass
    evidence = [_evidence(name, source, json.dumps(raw, ensure_ascii=False))]
    return RFQLineItem(product_name=product or None, material=material or None, gsm=gsm,
                       quantity=quantity, unit=lowered.get("unit") or None,
                       dimensions=_dimensions(lowered),
                       evidence=evidence)


def extract_attachment(name: str, content: bytes) -> Dict[str, Any]:
    kind = validate_attachment(name, content)
    rows, warnings, texts = parse(content, kind, limit=2000)
    items = [_row_to_item(row, row.get("source", {}), name) for row in rows]
    evidence = [_evidence(name, text, text.get("text", "")) for text in texts if text.get("text")]
    missing = []
    if not items:
        missing.append("line_items")
    if not any(item.quantity is not None for item in items):
        missing.append("quantity")
    return {"draft": RFQExtractionDraft(line_items=items, missing_fields=missing, evidence=evidence),
            "kind": kind, "sha256": attachment_hash(content), "warnings": warnings,
            "source": {"filename": Path(name).name, "sha256": attachment_hash(content)}}
