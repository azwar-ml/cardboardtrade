# Buyer Foundation

> The shared building blocks (data shapes, events, permissions, prompts, settings, tables) used by the buyer-side agents.
> Last verified against code: 2026-11-25

## What it does
This is a small shared layer. It has no web routes and no worker. Other buyer agents import it so they all describe evidence, events and permissions in the same way. It also creates three shared database tables for events, workflow runs and the audit log. Its own comment says it holds proposals and observations only. It does not allow writes, outside calls or messages by itself.

## Where the code is
| File | What it does |
|---|---|
| `__init__.py` | Exports `BuyerEventType`, `BuyerWorkflowEvent`, `BuyerAction`, `can_perform` |
| `contracts.py` | Data shapes: Evidence, BuyerLead, BuyerIntent, RFQLineItem, RFQRecord, MatchCandidate and more |
| `events.py` | Event names and the event shape |
| `permissions.py` | Actions and which role may do them |
| `interfaces.py` | Plain interface outlines for search, crawling, AI, workflow, repository, event sink |
| `providers.py` | Reads settings from env vars into one config object |
| `prompts.py` | Shared prompt text and a lookup by task name |
| `storage.py` | Creates the tables and saves events |
| `schema.sql` | Table definitions |

## API routes
None.

## Background work
None. `backend/main.py` calls `migrate_buyer_foundation(connection)` once at startup, before the other buyer modules are set up.

## Data it owns
Defined in `schema.sql`:
`buyer_workflow_events`, `buyer_workflow_runs`, `buyer_audit_log`.
It reads no tables from other modules.

## Settings (env vars)
| Name | What it controls |
|---|---|
| `BUYER_SEARCH_PROVIDER` | Search engine name. Default `duckduckgo` |
| `BUYER_CRAWLEE_ENABLED` | `1` (default) means page crawling is on |
| `BUYER_EMAIL_MODE` | Email mode. Default `local` |
| `SERPAPI_API_KEY`, `GEMINI_API_KEY` | Only checked for "is it set"; the value is never copied or shown |

## Connections
- **Uses:** Python `pydantic`, and the database connection passed in by the caller.
- **Used by:** `buyer_intent` (contracts, events, permissions, prompts), `buyer_matching` (Evidence, `CORE_RULES`, events), `buyer_rfq` (Evidence, RFQLineItem), `buyer_discovery` (`prompt_for`), `supplier_stock_monitor/email_workspace.py` (Evidence, RFQLineItem, used to build RFQ drafts from emails), and `main.py` (migration).

## Console UI
None directly.

## Tests
| Test file | What it checks |
|---|---|
| `backend/tests/test_buyer_foundation.py` | Contracts reject bad data, permissions, versioned prompts, event storage is idempotent |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_buyer_foundation.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/contracts-events.md](context/contracts-events.md) | Data shapes and event names |
| [context/permissions.md](context/permissions.md) | Who may do what |
| [context/providers-prompts.md](context/providers-prompts.md) | Interfaces, provider settings, prompts |
| [context/storage-audit.md](context/storage-audit.md) | Tables, events and the audit log |

## Known gaps

Related open questions: OQ-008, OQ-009, in [docs/OPEN_QUESTIONS.md](../../docs/OPEN_QUESTIONS.md).
- `providers.py` (`BuyerProviderConfig`) and `interfaces.py` are not imported by any other code found. The three `BUYER_*` env vars are therefore not read by any running feature (unclear whether another module reads them directly).
- `buyer_workflow_runs` has a table but nothing was found that writes to it, and the `WorkflowEnvelope` shape is unused outside tests.
- `storage.append_event` is only used in tests. Real modules write to `buyer_workflow_events` with their own SQL.
- Most prompts in `prompts.py` are not used. Only `buyer_relevance` (discovery) and the `CORE_RULES` text (intent, matching) are used.
- The permissions note says "route handlers still enforce auth". Matching and intent use it. Buyer RFQ uses its own admin check instead.
- The module docstring says "Stage 1" and "future buyer agents", which is out of date.
