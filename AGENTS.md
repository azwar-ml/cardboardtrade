# Shared project context for coding agents

Read [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) at the start of a task. It is the curated, tool-neutral project knowledge base. For implementation details, follow the linked as-built architecture and the README/context files beside the code. Treat the three-server design as proposed until code and deployment evidence prove otherwise.

Check the current working tree before changing files. Preserve the existing `frontend/data/trade.db`, backups, private configuration, and unrelated uncommitted changes. Do not claim provider activity, crawler results, delivered messages, or test success without checking them. Keep demo and mock data distinct from live business data.

When a task changes verified behavior or an accepted design decision, update the shared context, relevant module documentation, `docs/DECISIONS.md` when a decision is made, and the dated `docs/log/` entry. Record whether a statement is implemented, proposed, or unverified. Do not paste raw assistant chats or secrets into the knowledge base.

For QA or any local run that must not spend provider credit, start the backend with `CARDBOARD_DISABLE_PROVIDERS=1` and `STOCK_EMAIL_MODE=mock`, against a copy of the database. The latest functional status is in `docs/architecture/ACCEPTANCE_REPORT_2026-12-01.md`.

Tool-specific instructions may add workflow details. For frontend work, also read [frontend/AGENTS.md](frontend/AGENTS.md).
