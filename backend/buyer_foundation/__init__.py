"""Stage 1 shared contracts and infrastructure for buyer-side agents."""

from .events import BuyerEventType, BuyerWorkflowEvent
from .permissions import BuyerAction, can_perform

__all__ = ["BuyerEventType", "BuyerWorkflowEvent", "BuyerAction", "can_perform"]
