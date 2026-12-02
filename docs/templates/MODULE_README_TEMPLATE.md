# <Module name>

> One-line summary in plain English.
> Last verified against code: YYYY-MM-DD

## What it does
Two to five plain-English sentences. Say who uses it (an operator? another agent?) and what problem it solves. Avoid jargon.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes |
| ... | ... |

## API routes
Prefix: `/api/v1/<prefix>`. Guard: `admin` or `user`.
| Method + path | Purpose |
|---|---|

## Background work
List the workers, schedulers or recovery steps, and say where `backend/main.py` starts them. Write "None" if there are none.

## Data it owns
List the tables (or files) this module creates, and where the schema lives (`schema.sql` or inline `migrate()`). List the tables it **reads** from other modules separately.

## Settings (env vars)
| Name | What it controls |
|---|---|

## Connections
- **Uses:** the modules and external services this one calls.
- **Used by:** the modules that import this one.

## Console UI
The frontend components and pages that show this module, for example `frontend/components/console/X.tsx`.

## Tests
| Test file | What it checks |
|---|---|
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/<file>.py -q`

## In-depth context files
| File | Topic |
|---|---|
| [context/<topic>.md](context/<topic>.md) | ... |

## Known gaps
Links to the open questions about this module, for example `OQ-003` in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
