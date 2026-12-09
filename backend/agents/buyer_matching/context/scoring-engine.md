# Buyer Matching — Scoring engine

> Last verified against code: 2026-12-02

## Purpose
Compare one requirement with each offer using fixed rules, give a score, rank the results, and optionally add a plain-English summary. Rules decide eligibility. Scores only order the eligible ones.

## How it works, step by step
1. A job runs `service.execute`. It takes up to `candidate_limit` offers (verified first) and calls `engine.evaluate` for each. A small LangGraph flow has two steps: "constraints" then "explain".
2. `evaluate` collects **failed** rules (hard fail) and **unknown** items (needs checking). It checks: product form (carton, roll, sheet or board), offer expiry, material, grade, GSM (with tolerance), dimensions (with tolerance), unit match, available quantity, MOQ, lead time versus delivery date, delivery location, and budget.
3. Status is decided in this order. Any failure gives "Incompatible". Otherwise any unknown gives "Requires Clarification" (or "Requires Stock Reconfirmation" if the text mentions stock). Otherwise less stock than needed gives "Partial Quantity". Otherwise "Within Explicit Tolerance" or "Exact Compatible".
4. Compatible statuses get points from the saved weights: specification 40, coverage 25, freshness 10, lead time 10 (shrinks as days grow), same location 5.
5. `engine.rank` adds up to 10 price points, only among offers with the same currency and unit. The cheapest gets the full amount. Final order: compatible first, then score, then name similarity.
6. `ai.explain` runs only if the job asked for AI and `BUYER_MATCH_AI_AUTHORIZED=1`. It sends up to 20 facts and 20 questions to Gemini and accepts only a list of ids back. Any failure falls back to plain deterministic text.
7. `engine.allocate` splits quantity across chosen candidates when a proposal is saved (see the shortlist file).

## Key code
| Where | What |
|---|---|
| `engine.py:evaluate` | Hard rules and score |
| `engine.py:rank` | Price points and sort |
| `engine.py:allocate` | Quantity split |
| `ai.py:explain` | Optional Gemini summary |
| `normalization.py:terminology` | Fuzzy name similarity, used only as a tie-break |
| `service.py:execute` | Runs the flow |

## Data it reads and writes
Writes one row per candidate into `buyer_match_candidates` and the result into `buyer_match_jobs` when the job completes. Nothing is reviewed here. A human reviews afterwards.

## Rules, guards and edge cases
- Fuzzy matching never changes eligibility.
- Tolerances above the approved maximums (GSM 20, size 10 mm by default) fail the match.
- Different quantity unit bases fail. No weight-to-piece conversion.
- A budget in another currency is "unknown". There is no exchange rate.
- The AI prompt forbids changing rank, quantity or approvals and quoting prices. The answer is checked against the supplied ids.
- The AI call uses the shared supplier Gemini quota and credential. If quota is paused or the key is missing, it falls back.
- A job times out after `job_timeout` seconds (default 60).
- Rule version is the fixed string `buyer-match-v1`.

## Tests
`test_buyer_matching.py` covers materials, GSM boundary, size and quantity normalization, MOQ and lead, budget and price basis, ranking by currency group, the AI gate and mock AI failures. Location scoring has no obvious dedicated test (unclear).

## Change notes
- 2026-11-25: Initial write-up from code.

## Update 2026-12-02: material families and door-to-door delivery
- Material: the engine no longer compares material text exactly. `normalization.material_match()` maps board-build codes (K = kraft liner, T = test liner, W/WT = white top, M/F/C/CM = medium, so `K150/T125/K150` is kraft + test, corrugated) and free words (kraft, test liner, white top, duplex, corrugated) to families. Same family = compatible. Clearly different families (for example white top against kraft, or duplex against corrugated) = hard fail. If one side does not say enough, the result is "needs clarification", never a fail. GSM, ply and flute checks are unchanged.
- Delivery: we deliver door to door, so the buyer's place does not have to equal the supplier's place. If a delivery place is given, it must resolve to a country allowed by `buyer_market()` (Gulf, UK, USA, EU). A country outside that list is a hard fail that names the rule. A place we cannot recognise needs clarification. The date must not be in the past and must not be earlier than today plus the offer's lead days. When all this passes, a note says freight, customs, delivery cost and transit are confirmed at quotation (in export_quotes), not here.
- Tests: `backend/tests/test_buyer_matching.py` (export logistics and material family cases).
