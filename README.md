# Cardboard Package · Trade

Cardboard Package is an export trading platform for cardboard and paper packaging, run from Lahore. Buyers abroad send packaging requirements, and vendors in Pakistan share their inventory and capacity. The sales team, helped by 10 AI agents, matches the two.

The repo holds two apps that share one SQLite database (`frontend/data/trade.db`):

- **`frontend/`** is a Next.js public website plus the internal trading console.
- **`backend/`** is a FastAPI service that runs the AI agents: supplier discovery, catalog intake, qualification, stock monitor, buyer discovery, intent, matching, RFQ, export quotes, and operations.

## Quick start (Windows / PowerShell)

```powershell
# one-time setup
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements-dev.txt
cd frontend; npm ci; cd ..

# run (two terminals)
backend\.venv\Scripts\python backend\run.py        # API on http://127.0.0.1:8000
cd frontend; npm run dev                            # site and console on http://localhost:3000
```

`start-local.ps1` runs both apps with safety checks. It needs an existing `trade.db` and will never create or replace it.

For a fresh installation or a stopped, backed-up deployment, set the same absolute
`TRADE_DATA_DIR` in both services and run `python -m core.initialize` from
`backend/` before starting either service. See the
[deployment handover](deliverables/deployment/DEPLOYMENT_HANDOVER.md).

## Where to read next

| Doc | For |
|---|---|
| [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) | Shared, curated project knowledge for Codex, Claude, Antigravity, and people (start here) |
| [AGENTS.md](AGENTS.md) | Shared coding-agent guidance |
| [CLAUDE.md](CLAUDE.md) | Claude-specific project map and working rules |
| [.agents/rules/project-context.md](.agents/rules/project-context.md) | Antigravity workspace rule pointing to the shared context |
| [backend/README.md](backend/README.md) | How the backend and its agents fit together |
| [frontend/README.md](frontend/README.md) | How the website and console are built |
| [docs/OPEN_QUESTIONS.md](docs/OPEN_QUESTIONS.md) | Things we haven't decided yet |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Things we have decided, and why |
| [docs/log/](docs/log/) | Daily work log |
| [docs/guides/VISION.md](docs/guides/VISION.md) | What the business is trying to do |
| [deliverables/deployment/](deliverables/deployment/) | Deployment and operations handoff docs |
