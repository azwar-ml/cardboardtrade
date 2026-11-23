"""Protocols for provider/workflow adapters; implementations are added by later stages."""

from typing import Any, Optional, Protocol, Sequence

from .contracts import BuyerLead, BuyerIntent, MatchCandidate, RFQRecord
from .events import BuyerWorkflowEvent


class SearchProvider(Protocol):
    async def search(self, query: str, *, limit: int = 10) -> Sequence[dict[str, Any]]: ...


class EvidenceCrawler(Protocol):
    async def fetch(self, urls: Sequence[str]) -> Sequence[dict[str, Any]]: ...


class StructuredAIProvider(Protocol):
    async def extract(self, *, workload: str, evidence: Sequence[dict[str, Any]], schema: type[Any]) -> Any: ...


class BuyerWorkflow(Protocol):
    async def run(self, execution_id: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class BuyerRepository(Protocol):
    def existing_buyer(self, buyer_id: int) -> Optional[dict[str, Any]]: ...
    def existing_rfq(self, rfq_id: str) -> Optional[RFQRecord]: ...
    def eligible_inventory(self, requirement: dict[str, Any]) -> Sequence[dict[str, Any]]: ...


class BuyerEventSink(Protocol):
    def append(self, event: BuyerWorkflowEvent) -> bool: ...


