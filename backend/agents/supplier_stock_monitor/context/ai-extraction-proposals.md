# Supplier Stock Monitor — Reading replies and approving changes

> Last verified against code: 2026-11-29

## Purpose
Turns a supplier's reply into proposed inventory changes, shows the proof (exact quotes), and applies only the fields an Admin approves. AI is optional and is only a fallback.

## How it works, step by step
1. A trusted reply creates a row in `stock_jobs` (status "Received", or "Queued" if processing was requested). An Admin can queue it with POST `/messages/{id}/process` (up to 3 attempts).
2. The background worker (`workflow.worker`) takes the next Queued job and runs `run_job`, which runs a LangGraph graph with a 120 second limit. The graph has three steps in a straight line: **capture, extract, propose**.
3. **capture:** collects evidence text from the email body (quoted replies and "On ... wrote:" parts are removed), HTML tables, and each attachment (CSV, XLSX, PDF).
4. **extract:** `extraction.deterministic` reads the evidence with fixed patterns (SKU, quantity with unit, price with currency and unit, GSM, MOQ, lead days, size, valid-until and so on). Attachment rows use the same header rules as Agent #3 catalog intake. If this finds nothing, `ai.extract` is tried.
5. **propose:** inside one database transaction it checks the request is still open and the supplier eligible. It handles opt-out or decline wording. For each product it creates a `stock_proposals` row with before, proposed, evidence (quotes), warnings, errors and a change list (with percent changes flagged as significant at 20% for quantity and 5% for price by default). The request becomes "Under Review". If anything is missing or unclear, it adds a clarification draft email (a draft only).
6. An Admin reviews each proposal (POST `/proposals/{id}/review`): approve, reject, correct (needs an exact quote), ask for clarification, or match to an existing product.
7. `approve_proposal` applies **only the fields the Admin ticks**.

## The optional AI step (`ai.py`)
- Runs only if the setting `ai_enabled` is on and a valid Gemini key name is set (`STOCK_GEMINI_KEY_NAME`, with `STOCK_GEMINI_FREE_TIER_CONFIRMED` set to `true`).
- One request per job, input cut to 10,000 characters, output limit 1,400 tokens.
- The AI must return claims, each with an exact quote. The code checks that the quote, the value and the product reference all appear in the source text. Any mismatch rejects the whole result. AI values are labelled "Gemini suggestion; Admin review required".
- Results are cached by a hash, usage and cost are written to `stock_ai_usage`, and a "shared quota" block is set on a 429 error.
- Unavailable or off: processing continues without AI and adds a warning.

## What approval checks (`approve_proposal`)
- The proposal is Pending, the version matches, and it is linked to a product.
- The request is still open, the supplier eligible, and the inventory unchanged since extraction.
- No newer supplier confirmation already exists.
- No extraction errors remain. Fields must be chosen explicitly.
- Quantity needs unit, availability, and availability must be Confirmed or Unavailable. Price needs currency and price unit. Currency changes need a reviewed price (no conversion).
- Operations `enforce_action('inventory_approval', ...)` must pass.
- For `items` (ready stock): prices must be per piece; USD prices need the `fx_pkr_per_usd` setting in the `settings` table and an explicit FX acknowledgement. Size, board, gsm changes are refused (use Agent #3). "Unavailable" sets the item status to offline.
- For catalog products: the catalog data is updated and re-validated.
- Then `stock_watch` gets the details, last-confirmed time and source message; a `stock_events` row and an audit entry are written.

## Key code
| Where | What |
|---|---|
| `workflow.py:graph`, `capture`, `extract_node`, `propose` | The reply pipeline |
| `workflow.py:approve_proposal` | The only place stock changes inventory |
| `workflow.py:recover` | Restart recovery |
| `extraction.py:deterministic`, `validate_record`, `classify`, `clean_text` | Fixed-rule reading and checks |
| `ai.py:extract`, `configuration` | Optional Gemini fallback |
| `api.py:proposal_review` | Review route |

## Data it reads and writes
Reads `stock_messages`, `stock_attachments`, `stock_requests`, `stock_watch`, `items`, `catalog_products`, `settings`. Writes `stock_jobs`, `stock_proposals`, `stock_events`, `stock_ai_usage`, `stock_ai_cache`, `stock_audit`, and **`items` and `catalog_products`**. The proposals are automatic; the inventory writes only happen on Admin approval. The opt-out and decline rules in `propose` are automatic without review.

## Rules, guards and edge cases
- Availability words are classified: "previous / last week" means Historical (blocks approval), "out of stock" means Unavailable, "subject to" means Conditional, "estimated" means Estimated, "in stock / current stock" means Confirmed, else Unknown.
- Two sources in one message that disagree are flagged as a conflict and need clarification.
- Products the supplier did not mention keep their old values and trigger a clarification draft.
- A product not in the request is flagged "New or ambiguous product" and cannot be approved until matched.
- kg and ton quantities are converted only between each other. Other unit differences are errors.
- A timeout or error marks the job "Failed" with a safe message; the source stays; an Admin can retry.

## Tests
`test_stock_monitor.py` and `test_resend_integration.py` (CSV reply, field-selective approval). Gemini paths are probably mocked; a live check script exists elsewhere (`verify_gemini_workloads_live.py`), not covered here.

## Change notes
- 2026-11-25: First written from the code.

## Opt-out and decline wording (2026-11-29)
- Before the opt-out and decline patterns run, `extraction.strip_footer` removes the signature (everything after a `--` line) and common footer lines (sent from my phone, click to unsubscribe, you are receiving this email).
- Opt-out (conservative): the supplier is marked `opted_out`, unsent drafts are cancelled and no clarification draft is written. Other open requests of that supplier go to `Under Review` for an admin. They are not declined. The audit row lists them.
- The reply is still read and proposals are still created, so an admin can see any stock details.
- Decline wording: if the reply has no stock details, this one request is declined, as before. If it has stock details (for example "cannot supply item B, but item A is 500 pcs") the proposals are created and an audit row asks the admin to review.
- Open question: OQ-036 covers the wording-only matching that is still used.
