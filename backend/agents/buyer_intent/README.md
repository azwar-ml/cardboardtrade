# Buyer Intent

> Reads buyer enquiries and RFQs, pulls out what the buyer asked for, and tells staff what to review first.
> Last verified against code: 2026-12-01

## What it does
Staff pick buyer messages (enquiries, RFQs, past RFQ events, buyer replies). The module reads each one with fixed word rules and lists what the buyer asked for, what is missing, and how urgent it looks. It gives each result a "review priority" number. A person must approve every result. Approved, complete results can be handed to buyer matching. The module never emails a buyer and never creates a quotation.

## Where the code is
| File | What it does |
|---|---|
| `api.py` | HTTP routes and the three login guards |
| `sources.py` | Loads a source record, checks who may see it, makes its version |
| `rules.py` | Word rules, requirement extraction, priority number |
| `ai.py` | Optional Gemini step with strict checks |
| `prompts.py` | AI task wording and version |
| `service.py` | Queue a job, run it, save the result, detect changes, background worker |
| `models.py` | Data shapes and the settings |
| `storage.py` | Creates tables, reads settings, writes the audit log |
| `schema.sql` | Tables and triggers |

## API routes
Prefix: `/api/v1/buyer-intent`. Guard: `user` (any signed-in user with buyer READ permission, which means admin or sales). This is not an admin-only guard. Inside, some routes need more: `reviewer` (admin or sales) for changes, and `admin` for settings and clarification drafts.
| Method + path | Purpose |
|---|---|
| GET `/summary` | Counts and provider status |
| GET `/sources` | Sources that can be analysed (up to 100) |
| POST `/analyze` | Queue analysis for 1 to 25 sources (reviewer) |
| GET `/signals`, `/opportunities` | List latest results, filter by text, status, category |
| GET `/signals/{id}` | One result with reviews, changes and follow-ups |
| POST `/signals/{id}/review` | Approve, reject or reopen (reviewer) |
| POST `/signals/{id}/priority` | Override the priority (reviewer) |
| POST `/signals/{id}/clarification` | Draft a clarification through RFQ Triage (admin) |
| GET `/signals/{id}/handoff` | Approved requirements for matching |
| GET `/changes` | Recent changes between versions |
| GET `/followups`, POST `/followups/{id}` | List or update a recommended follow-up (reviewer) |
| GET `/jobs`, POST `/jobs/{id}/retry` | Job list, retry a failed job (reviewer) |
| GET `/activity` | Audit entries (admin sees all, others see their own) |
| GET / POST `/settings` | Read settings; save settings (admin) |

## Background work
- `service.py:worker` loops every 5 seconds. `backend/main.py` starts it as the task `buyer-intent-worker`.
- `service.py:recover` runs at start-up and marks Running jobs as Failed. It is called from `main.py`.
- The worker runs one Queued job per loop. Only when the setting `event_processing` is on does it also scan for new or changed sources and queue them.

## Data it owns
Schema is in `schema.sql`, applied by `storage.py:migrate` (called from `main.py`).
- `buyer_intent_settings`, `buyer_intent_source_versions`, `buyer_intent_scan_cursor`, `buyer_intent_jobs`, `buyer_intent_assessments`, `buyer_intent_reviews`, `buyer_intent_changes`, `buyer_intent_followups`.
- Triggers in the schema bump a version number when source rows change.
- Assessments and reviews cannot be edited or deleted (database triggers block it).
- It also writes `buyer_workflow_events` and `buyer_audit_log` (shared buyer tables).
- Reads from other modules: `enquiries`, `contacts`, `buyers`, `buyer_rfqs`, `buyer_rfq_workflow`, `buyer_rfq_extractions`, `buyer_rfq_replies`, `buyer_rfq_clarifications`, `buyer_events`, `sendout_messages`, `sendouts`, `buyer_discovery_leads`, `users`, `sessions`.

## Settings (env vars)
| Name | What it controls |
|---|---|
| `BUYER_INTENT_AI_AUTHORIZED` | Must be `1` to allow the Gemini step. Default off. |

Other options are stored in the database (table `buyer_intent_settings`), not in env vars. See the rules context file.

## Connections
- **Uses:** `buyer_foundation` (event, evidence and permission types), `agents/supplier_qualification` (Gemini client), `agents/supplier_discovery` (database connection), `agents/buyer_rfq` (reviewed RFQ data, clarification drafts), `agents/operations` (approval check on settings).
- **Used by:** `agents/buyer_matching` (imports the login guards, source loader, rules and the handoff route) and `agents/export_quotes/api.py` (imports the `admin` guard).

## Console UI
- `frontend/components/console/BuyerIntentDashboard.tsx` (calls `/api/console/buyer-intent/...`)
- `frontend/components/console/RFQReviewDashboard.tsx` also refers to intent.

## Tests
| Test file | What it checks |
|---|---|
| `test_buyer_intent.py` | Rules, jobs, review, changes, hand-off |
To run this module's tests: `cd backend; .venv\Scripts\python -m pytest tests/test_buyer_intent.py -q` (tests were not run for this document).

## In-depth context files
| File | Topic |
|---|---|
| [context/source-scanning.md](context/source-scanning.md) | Which records are read, versions, scan cursor |
| [context/rules-ai-assessment.md](context/rules-ai-assessment.md) | Word rules, optional AI, prompts |
| [context/review-priority.md](context/review-priority.md) | Priority number and human review |
| [context/change-detection.md](context/change-detection.md) | Finding what changed between versions |
| [context/followups-handoff.md](context/followups-handoff.md) | Follow-ups and hand-off to RFQ and matching |

## Known gaps

Related open questions: OQ-002, OQ-014, in [docs/OPEN_QUESTIONS.md](../../../docs/OPEN_QUESTIONS.md).
- The prefix guard is `user`, so the list and detail routes are open to any admin or sales user. Access to each record is then limited by buyer ownership (sales users only see their own buyers). Unclear if this is the intended rule.
- The settings screen reports `internal_tasks_supported: false`. Follow-ups are only status records. They do not create tasks.
- Only English word rules exist. Other languages fall to "general enquiry" or "insufficient information".
- Unit "pallets" is not converted. It is flagged as a missing field.
- Unclear whether `BuyerIntentDashboard.tsx` shows every route listed above (not checked line by line).

## Security notes (2026-12-01)
- Console sessions are looked up through `core/auth.py` (`session_user`). The database holds sha256(cookie), so old plaintext session rows no longer match and users sign in again. The role rule of this API is unchanged.

