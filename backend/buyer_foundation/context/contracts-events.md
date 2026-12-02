# Buyer Foundation — Contracts and events

> Last verified against code: 2026-11-25

## Purpose
Give every buyer agent the same data shapes and the same list of event names, so records and events look alike across agents.

## How it works, step by step
1. Other modules import shapes from `contracts.py` and build objects with them. All shapes reject unknown fields (`extra="forbid"`).
2. `Evidence` is the core shape: a source, an optional quote, location, time and method. Most other shapes carry a list of evidence.
3. When a module wants to record something that happened, it makes a `BuyerWorkflowEvent` (from `events.py`) with an event type, an aggregate type and id, and an idempotency key. A new event id and UTC time are filled in automatically. `requires_review` defaults to true.
4. The event is saved in `buyer_workflow_events` (see the storage file). The unique idempotency key stops duplicates.

## Key code
| Where | What |
|---|---|
| `contracts.py:Evidence` | Source and quote for any claim |
| `contracts.py:BuyerLead`, `BuyerCategory`, `BuyerLeadStatus` | A possible buyer found by research, pending review |
| `contracts.py:BuyerIntent`, `IntentCategory`, `BuyingRequirement` | What a buyer wants. Stated and inferred items are kept apart |
| `contracts.py:NormalizedRequirement` | A cleaned value with source value and unit |
| `contracts.py:MatchCandidate` | Score 0 to 100 plus failed constraints |
| `contracts.py:RFQLineItem`, `RFQRecord` | RFQ lines and RFQ summary |
| `contracts.py:WorkflowEnvelope` | A run record for buyer_discovery, buyer_intent, buyer_matching or buyer_rfq |
| `events.py:BuyerEventType` | Event names such as `buyer.discovered`, `rfq.received`, `match.requested`, `match.invalidated`, `quotation.drafted` |
| `events.py:BuyerWorkflowEvent` | The event shape |

## Data it reads and writes
Nothing itself. These are only shapes. Events are saved by the caller.

## Rules, guards and edge cases
- Unknown values stay empty (None). The shapes do not invent data.
- `MatchCandidate.score` must be between 0 and 100. `RFQLineItem` numbers cannot be negative.
- `BuyerIntent.review_required` and `RFQExtractionDraft.review_required` default to true.
- `buyer_matching` writes events with the plain strings `match.requested` and `match.invalidated`. These match enum values. Its other internal events use a separate table.
- `buyer_intent` uses `RFQ_UPDATED`, `ENQUIRY_UPDATED` and `BUYER_REPLY_RECORDED`.
- Several event names (for example `quotation.approved`, `buyer.discovered`) are not emitted by any code found (unclear).
- `RFQRecord` and `BuyerLead` are used in tests only. `MatchCandidate` is used in tests only (buyer_matching has its own richer candidate shape).

## Tests
`test_buyer_foundation.py`: `test_contracts_are_evidence_first_and_unknown_safe`, `test_rfq_requires_valid_source_and_timestamp`.

## Change notes
- 2026-11-25: Initial write-up from code.
