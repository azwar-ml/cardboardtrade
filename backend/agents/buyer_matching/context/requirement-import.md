# Buyer Matching — Requirement import

> Last verified against code: 2026-12-02

## Purpose
Bring a buyer's request into the matching module as a clean, versioned "requirement". Each requirement keeps the original quote as evidence. A person must approve it before matching can use it.

## How it works, step by step
1. A user calls `GET /sources`. `requirements.available` looks at up to 100 each of: RFQs in state "Ready for Matching" (table `buyer_rfq_workflow`), intent assessments with an "Approved" review (`buyer_intent_reviews`), and enquiries whose subject is not "selling request" (`enquiries`). Sources that fail checks are skipped.
2. The user calls `POST /requirements/import` with a source type (`rfq`, `intent` or `enquiry`) and an id. `requirements.source` loads it.
3. For an **RFQ**: it must be linked to a real buyer whose country is known and outside Asia (`requirements.owner` checks this for every source and for manual requirements), be "Ready for Matching", and have the review status "Approved source requirements". Each approved line item (not rejected) becomes one requirement.
4. For an **enquiry**: the buyer-intent rules read the text and produce one requirement.
5. For an **intent** assessment: the intent handoff is read. Items named `item_N.field` become separate requirements.
6. Each requirement is cleaned by `normalization.normalize`. Quantities become kg, pcs or sheets (tons become kg). Sizes need explicit mm, cm or inches and become mm. Material names are mapped to a short list (for example "corrugated board" becomes "corrugated"). The delivery date must be a calendar date.
7. `requirements.save` stores it in `buyer_match_requirements`. RFQ and intent imports start as "Approved". Enquiry imports and manual ones start as "Needs Review".
8. An admin can approve or reject with `POST /requirements/{id}/review`. This calls `enforce_action('buyer_requirement_approval', ...)`.

## Key code
| Where | What |
|---|---|
| `requirements.py:source` | Loads and converts a source |
| `requirements.py:from_fields` | Builds a requirement from named fields |
| `requirements.py:save` | Validates and stores a requirement |
| `requirements.py:get` | Reads one and marks it stale if the source changed |
| `requirements.py:owner` | Checks the buyer is real, not demo, not blocked, and visible to the user |
| `normalization.py:normalize`, `quantity`, `dimensions`, `material` | Standard forms |

## Data it reads and writes
Reads: `buyer_rfq_workflow`, `buyer_intent_reviews`, `enquiries`, `buyers`, plus RFQ, intent and enquiry content loaded through `buyer_intent.sources`.
Writes: `buyer_match_requirements`, `buyer_match_requirement_reviews`, and the audit log.
RFQ and intent imports are approved automatically because a person already reviewed them upstream. Enquiry and manual ones need an admin to approve.

## Rules, guards and edge cases
- A requirement needs at least one evidence quote. Otherwise import fails with 422.
- Imports are idempotent. The same source, key and version returns the same row.
- A requirement row cannot be edited later. A changed source gives a new version, and the old row shows `stale`.
- A user only sees buyers assigned to them. Admins see all.
- Unknown units, bad sizes or bad dates give a 422 error with a message.
- Tons convert to kg exactly. No other conversion (for example weight to pieces) is allowed.

## Tests
`backend/tests/test_buyer_matching.py` covers units, sizes, RFQ import with corrections, and intent and enquiry handoff. Manual import has no clear dedicated test (unclear).

## Change notes
- 2026-11-25: Initial write-up from code.

## Update 2026-12-02: editing a requirement
`POST /api/v1/buyer-matching/requirements/{id}/revise` (Admin) changes only quantity, delivery location and delivery date. It does not edit the old row. It creates a new requirement (source type manual, status Needs Review) with the original evidence, closes the old one as Rejected with a review note, and writes an audit entry. The new revision must be approved again before matching. The Buyer Requirements tab has an "Edit requirement" button for this.
