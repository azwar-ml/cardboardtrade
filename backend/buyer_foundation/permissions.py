"""Server-side permission vocabulary shared by all future buyer agents."""

from enum import Enum
from typing import Mapping


class BuyerAction(str, Enum):
    READ = "buyer.read"
    RESEARCH = "buyer.research"
    REVIEW = "buyer.review"
    MATCH = "buyer.match"
    DRAFT_COMMUNICATION = "buyer.draft_communication"
    APPROVE_QUOTE = "buyer.approve_quote"
    SEND_COMMUNICATION = "buyer.send_communication"
    MODIFY_BUSINESS_RECORD = "buyer.modify_business_record"


ROLE_ACTIONS: Mapping[str, frozenset[BuyerAction]] = {
    "admin": frozenset(BuyerAction),
    "sales": frozenset({BuyerAction.READ, BuyerAction.RESEARCH, BuyerAction.REVIEW, BuyerAction.MATCH, BuyerAction.DRAFT_COMMUNICATION}),
}


def can_perform(role: str, action: BuyerAction) -> bool:
    """Return whether a role may request an action; route handlers still enforce auth."""
    return action in ROLE_ACTIONS.get(role, frozenset())
