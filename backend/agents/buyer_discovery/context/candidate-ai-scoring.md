# Buyer Discovery — Candidate checks and optional AI

> Last verified against code: 2026-12-02

## Purpose
Turns a fetched web page into a "candidate" buyer, or rejects it. There is no number score. The judgement is made by word patterns. An optional AI call adds notes but never creates or approves a lead.

## How it works, step by step
1. `candidates.py:from_evidence` gets the page evidence. It rejects search-result snippets and vague names such as "Home", "Welcome", "About us".
2. It never builds a company name from a web address. The name must come from the page.
3. It looks for words in the page text:
   - Normal mode: an industry word (food, beverage, pharmaceutical, textile, electronics, consumer goods, fmcg) next to "manufacturing, production or processing". If found, the type is "Potential packaging consumer". Otherwise it is "Uncertain business; Admin review required".
   - If the page looks like a packaging maker or seller and not a consumer, it is rejected.
   - International mode: looks for an importer, distributor or wholesaler of packaging (confidence 70), or fulfillment and logistics (confidence 50, "Potential end buyer"). If none is found, it is rejected.
4. All results say "purchasing intent unverified". In international mode the matching text is kept as `demand_excerpt`.
5. If the job setting `ai_enrichment` is on, `ai.py:enrich` runs once.

## Key code
| Where | What |
|---|---|
| `candidates.py:Candidate` | Allowed fields for a candidate |
| `candidates.py:from_evidence` | Pattern checks and buyer type |
| `ai.py:enabled` | Reads `BUYER_DISCOVERY_AI_AUTHORIZED` |
| `ai.py:enrich` | One Gemini call with strict checks |
| `jobs.py:run_job` | Calls both |

## Data it reads and writes
- AI writes one row to `buyer_discovery_ai_runs` per job (status and detail).
- The AI result is stored inside the lead's evidence. It does not change the lead status or its fields.

## Rules, guards and edge cases
- AI needs `BUYER_DISCOVERY_AI_AUTHORIZED=1`, the job setting `ai_enrichment`, and a Gemini credential shared with supplier qualification.
- Only one AI request per job. The slot is reserved in the database first, so a restart cannot cause a second request.
- At most 5 pages, 1,500 characters each, and 10,000 bytes in total are sent.
- The reply must match a strict shape. Every note needs a quote that really appears in the page, and each fact must appear inside its own quote. If any check fails, the whole AI result is dropped and the job carries on.
- The prompt tells the model not to invent purchase orders, contacts or active demand.
- If the shared Gemini quota is paused, the AI step is skipped.
- The AI status is saved as Disabled, Unavailable, Skipped or Available.

## Tests
`test_buyer_candidates.py` covers the candidate checks. Tests for the AI checks: not confirmed.

## Change notes
- 2026-11-25: First written from the current code.
- 2026-12-02: industry tags use explicit keyword sets; 3PL pages get buyer type 3PL fulfillment center; listing pages are refused. See [lead-quality.md](lead-quality.md).
