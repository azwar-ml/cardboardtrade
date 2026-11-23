"""Configuration boundary for existing search, Gemini, Crawlee and Resend adapters."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class BuyerProviderConfig:
    search_provider: str = "duckduckgo"
    serpapi_enabled: bool = False
    gemini_enabled: bool = False
    crawlee_enabled: bool = True
    email_mode: str = "local"
    buyer_discovery_schedule_enabled: bool = False

    @classmethod
    def from_environment(cls) -> "BuyerProviderConfig":
        return cls(
            search_provider=os.getenv("BUYER_SEARCH_PROVIDER", "duckduckgo"),
            serpapi_enabled=bool(os.getenv("SERPAPI_API_KEY")),
            gemini_enabled=bool(os.getenv("GEMINI_API_KEY")),
            crawlee_enabled=os.getenv("BUYER_CRAWLEE_ENABLED", "1") == "1",
            email_mode=os.getenv("BUYER_EMAIL_MODE", "local"),
            buyer_discovery_schedule_enabled=False,
        )

    def safe_summary(self) -> dict[str, object]:
        return {
            "search_provider": self.search_provider,
            "serpapi_enabled": self.serpapi_enabled,
            "gemini_enabled": self.gemini_enabled,
            "crawlee_enabled": self.crawlee_enabled,
            "email_mode": self.email_mode,
            "buyer_discovery_schedule_enabled": False,
        }
