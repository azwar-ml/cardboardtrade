# Operations — Pricing and compliance policy

> Last verified against code: 2026-12-02

## Purpose
Policies are the rules an admin sets. The pricing policy says the minimum margin. The compliance policy says how to treat quarantined stock, unverified catalog items and protected actions. Quote checks and guards follow the newest saved version.

## How it works, step by step
1. An admin sends `POST /pricing/policy` or `POST /compliance/policy`.
2. `configure()` starts a write transaction and loads the current version.
3. For the pricing policy only, `enforce_configuration` runs first, so the compliance policy can block pricing changes.
4. If the new content is the same as the current one, the current version is returned and nothing is saved.
5. Otherwise a new row goes into `ops_policy_versions` and a "Policy version saved" line goes into `ops_audit`.
6. `POST /pricing/evaluate` checks one quote (or a multi-line quote) against the pricing policy. See below.

**Policy fields**
- Pricing: `minimum_margin` (must be 7 to 12 since D-009; `POST /pricing/policy` returns 422 outside it), `low_margin` (Block, Needs Review or Warning), `reason` (8 to 500 characters).
- Compliance: `stock_quarantine` and `unverified_catalog` (each Block, Needs Review, Warning or Allow), `quote_authorization` (Allow or Block, optional), `protected_actions` (a map from an action name to Allow, Block or Needs Review), and `reason`.
- Protected action names: supplier_qualification, catalog_publication, inventory_approval, rfq_progression, buyer_matching, buyer_requirement_approval, shortlist_approval, pricing_exception, commercial_outbound, agent_configuration.

**How a quote is checked (`pricing.py:evaluate`)**
A quote can get these findings. The worst one decides the result (Allow, Warning, Needs Review, Block).
- POLICY_REQUIRED, QUOTE_EXPIRED_OR_INVALID, SELLING_PRICE_REQUIRED, LOGISTICS_COST_REQUIRED, UNVERIFIED_INVENTORY (all Block).
- QUANTITY_OUTSIDE_STOCK_OR_MOQ, FRESH_SUPPLIER_PRICE_REQUIRED, INVALID_SUPPLIER_PRICE, VERIFIED_EXCHANGE_RATE_REQUIRED, INVALID_STOCK_QUANTITY_OR_PRICE_BASIS (all Block).
- Owner band (D-009, `band_findings`): gross margin below 7 or above 12 gives BELOW_OWNER_MARGIN_BAND or ABOVE_OWNER_MARGIN_BAND. Both always Block. If the saved Operations minimum is outside 7-12, the result is PRICING_POLICY_OUTSIDE_OWNER_BAND (Needs Review). Otherwise a margin below the Operations minimum gives BELOW_MINIMUM_MARGIN, with the outcome set by `low_margin`.
- For a quote tied to a shortlist: SHORTLIST_ALLOCATION_MISMATCH (Block) if the quantity does not match the approved allocation.
- For multi-line quotes: INCOMPLETE_OR_DUPLICATE_ALLOCATIONS and INCONSISTENT_QUOTE_CURRENCY (Block). The margin is checked on the total.

The calculation gives supplier cost, landed cost, revenue, gross profit, gross margin and markup, all as text so no digits are lost.

## Key code
| Where | What |
|---|---|
| `api.py:configure` | Saves a policy version |
| `api.py:policy` | Loads the newest version for an agent |
| `api.py:price`, `quote_result`, `multi_quote_result` | Run a quote check |
| `api.py:persist` | Saves an evaluation once; the same inputs return the same row |
| `pricing.py:evaluate`, `consolidate` | The rules and the maths |
| `api.py:summary` | Working out Setup Required, Needs Review or Active |

## Data it reads and writes
Writes `ops_policy_versions`, `ops_evaluations`, `ops_audit`. Reads shortlists, inventory offers and settings from Buyer Matching. All saves are by an admin request. Nothing runs by itself.

## Rules, guards and edge cases
- The status is "Setup Required" if there is no policy, or if the pricing guard has no verified inventory.
- A policy version is never edited. Each change adds a row.
- Evaluations are saved once per unique input. Asking the same question twice gives the same row.
- Quotes tied to a shortlist need the shortlist to be Approved and current, or the call returns 409.
- Margin is checked on `selling_price x quantity`, so the selling price is a per-unit price.
- Policy save for the pricing guard can be blocked by a compliance rule on `agent_configuration`.

## Tests
`test_registered_admin_policy_price_persistence_and_idempotency`, `test_currency_moq_missing_inputs_and_expiry`, `test_pricing_accepts_only_current_approved_shortlist_allocation`, `test_multi_allocation_quote_and_exact_email_binding`.

## Change notes
- 2026-11-25: First write-up.
- 2026-12-02: Owner decision D-009. The band is fixed at 7-12 percent and the Operations minimum can only raise the floor inside it. Band findings were added to the rules above.
