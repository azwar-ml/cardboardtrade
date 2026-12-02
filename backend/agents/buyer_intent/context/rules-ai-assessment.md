# Buyer Intent — Rules, AI and prompts

> Last verified against code: 2026-11-25

## Purpose
Turns a source text into an "assessment": the kind of request, the stated requirements, what is missing, and recommended actions. Fixed word rules always run. AI is optional and can only add things that are proved by a quote.

## How it works, step by step
1. `rules.py:analyze` reads the original message (not the extra data around it).
2. `classify` removes sentences that look like instructions to an AI ("ignore previous", "system prompt", "act as"). It also removes sentences with "do not", "no longer", "never", "not ready". Then it matches English patterns for these categories: pricing enquiry, sample request, stock availability, formal RFQ, purchase readiness, delivery enquiry, negotiation, product information, follow-up. RFQs and buyer events always get "formal RFQ". With no match it is "general enquiry" (20 or more characters) or "insufficient information". Only categories switched on in settings are kept.
3. Requirements are pulled out with patterns: quantity and unit (pcs, pieces, sheets, kg, tons, boxes, pallets), gsm, dimensions (mm, cm, inch converted exactly to mm), material, product, recurring demand, samples, delivery date, quote deadline, delivery location, payment terms, budget, currency. For RFQs the reviewed line items are added too. A value is only kept if its text is really in the source.
4. Missing fields are checked against: product, material, gsm, dimensions, quantity, delivery location, delivery date. Missing items on each RFQ line are listed too. A formal RFQ with no quote deadline adds "quote_deadline".
5. Problems go into `ambiguities`: conflicting values, unsupported unit (pallets), expired date, a changed quantity between original and corrected lines, and instruction-like text.
6. Dates in `YYYY-MM-DD` form set urgency: within 7 days is high, later is medium, past dates are flagged as expired.
7. Recommended actions: confirm each missing field, review ambiguities, prepare an internal quote review (for pricing or RFQ sources), and review ageing sources.
8. If AI was requested for the job, `ai.py:enrich` runs once. Otherwise the status says "Disabled — deterministic analysis".

## Key code
| Where | What |
|---|---|
| `rules.py:PATTERNS` | Category patterns |
| `rules.py:classify` | Category choice |
| `rules.py:analyze` | Whole analysis; returns result, priority, rationale, completeness, opportunity flag |
| `ai.py:authorized` | Reads `BUYER_INTENT_AI_AUTHORIZED` |
| `ai.py:enrich` | One Gemini call and checks |
| `prompts.py:prompt` | Wording for each AI task; version `buyer-intent-v1` |
| `models.py:Assessment` | The saved shape |

## Data it reads and writes
- Reads the saved source snapshot. Saves the assessment in `buyer_intent_assessments` (see service). AI reserve flag is on `buyer_intent_jobs.ai_status`.
- Nothing here is final. Every assessment has `review_required` set to true.

## Rules, guards and edge cases
- AI needs three things: the job asked for it (`use_ai`), `BUYER_INTENT_AI_AUTHORIZED=1`, and a Gemini credential (shared with supplier qualification). If any is missing, rules alone are used.
- One AI request per job. The source must be 12,000 bytes or less, and the shared Gemini quota must not be paused.
- Every AI requirement needs a quote that really appears in the source with the right source id and version. Facts must appear inside their quote. Every AI category must also be backed by the word rules. If a check fails, the AI result is dropped and the status says "Unavailable — deterministic fallback".
- AI interests are stored apart from stated facts.
- Retry of a failed job always turns AI off.
- Model version is "deterministic-rules-v1" unless AI succeeded.
- Prompt wording says industry relevance is not buying intent and never to contact the buyer. Prompt tasks `summary`, `changes`, `opportunity`, `clarification` and `followup` exist in `prompts.py`. I found only `rfq` and `enquiry` used by `ai.py`. Unclear if the others are used elsewhere.

## Tests
`test_buyer_intent.py`. Specific rule cases covered: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
