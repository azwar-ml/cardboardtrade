# Alternative sourcing

> What an admin can do when matching finds no usable verified supplier offer.
> Last verified against code: 2026-12-01

## Why it exists
Matching only uses verified supplier offers. When there are none, or the saved shortlist does not cover the full quantity, the buyer need is stuck. A Sourcing Request lets an admin record exactly what is missing and track the search for new suppliers, with a full audit trail.

## What it never does
- It never starts supplier research by itself. "Queue supplier research" only records the search to run. An admin must start it in Supplier Discovery.
- It never contacts a supplier or buyer, and never makes up stock, prices or evidence.
- It does not change any supplier_discovery file. Leads found there are linked to the request by an admin.

## Code
`backend/agents/buyer_matching/sourcing.py`, routes under `/api/v1/buyer-matching/sourcing`. UI: `frontend/components/console/AlternativeSourcing.tsx`, shown as the "Alternative Sourcing" tab in `BuyerMatchDashboard.tsx`. Each requirement row also has an "Alternative sourcing" button.

## When a request can be created
The latest match job of the requirement must be finished, current and not waiting for clarification, and one of these must be true:
- `NO_ELIGIBLE_OFFER`: no usable candidate (compatible and not rejected).
- `SHORTLIST_INCOMPLETE`: shortlists exist but none covers the full quantity.
Otherwise the API answers 409. Only one open request per requirement is allowed (a database unique index). A closed or cancelled request frees the requirement.

## Snapshot
Saved once and never edited: buyer, product, material, grade, GSM, dimensions, quantity, unit, destination, needed-by date, why it is missing, and the match job. Supplier categories are suggested from keywords (for example "corrugated" gives "Corrugated boxes and cartons"). They are a starting list for a person to confirm.

## Status flow
Open, Research queued, Candidates found, Offers verified, Closed or Cancelled.
- Queue research: if no search provider key is set, the request stays Open and shows "Blocked: search provider not configured" with the exact next step and a link to `/console/admin/agents/supplier-discovery`. If a provider is set, the status becomes "Research queued", still waiting for an admin to run it.
- Candidates found: needs at least one linked discovery lead.
- Offers verified: needs the request to be at Candidates found and at least one verified inventory offer to exist.
- Closed or Cancelled need a reason.
- Re-run matching: only at Offers verified. It queues a normal match job for the same requirement.

## Tables (additive)
`buyer_sourcing_requests`, `buyer_sourcing_candidates`, `buyer_sourcing_events`. Snapshots and history cannot be edited or deleted (triggers). Every action also writes to `buyer_audit_log`.

## Permissions
Any signed-in user who can see the buyer can read. Creating, queueing, linking, status changes and re-run need an admin.

## Tests
`backend/tests/test_alternative_sourcing.py`.
