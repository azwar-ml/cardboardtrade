# Discovery code gap review

> Static review of the working tree on 2026-11-29. This records observed code behavior and the changes required by the geographic and buyer-segment policy. Live provider behavior has not been verified here.

## Desired policy

Suppliers must operate in Pakistan. Buyers may be anywhere outside the UN M49 Asia region and may be B2B businesses or small commercial purchasers, including startups, retailers and shops, when they buy packaging in bulk. Payment and binding commercial exceptions still need human approval.

## Current issues and priority

| Priority | Evidence in current code | Issue | Required change |
|---|---|---|---|
| High | `buyer_discovery/management.py:Settings`, `control.py`, `scheduler.py` | The old default was Pakistan/Lahore; existing saved singleton schedules can retain old values. | New defaults use United States and international mode. Preflight and scheduler block Asia/unknown countries. Old scopes remain saved and blocked until Admin edits them; add a versioned migration and clear UI notice for those records. |
| High | `buyer_discovery/geography.py`, `jobs.py`, `api.py` | Country equality alone previously allowed Pakistan research and approval. | Current working tree uses a checked-in UN M49 country table, checks page evidence and requested country by ISO code, and blocks approval of Asian/unknown leads. Add operating-country versus delivery-country fields and policy-version audit on each decision. |
| High | `buyer_discovery/candidates.py:from_evidence` | Consumer evidence originally recognized selected manufacturing sectors, packaging importers/distributors/wholesalers, and fulfillment. | Current working tree adds bounded evidence patterns for bulk-buying startups, brands, ecommerce and retailers with regression tests. It still needs a structured segment taxonomy, quantity capture and a labeled precision benchmark. |
| High | `buyer_discovery/providers.py:query_for`, `queries_for` | Non-international query fallback still says Pakistan; international variants favor importers, distributors, wholesalers and manufacturing. | Generate segment-specific queries for non-Asian countries and bulk-buying startups/retailers; avoid conflating buyer segment with industry. |
| High | `buyer_discovery/jobs.py:run_job` | Before this review, the normal-mode save path reset duplicate leads to `Pending Review`. | Fixed in current working tree; regression test added. |
| High | `supplier_discovery/extraction.py:extract` | It requires a company name, packaging term and mention of Pakistan. A text mention alone does not establish operating location. | Add structured facility/address evidence and verification status; only verified Pakistani suppliers can publish matchable offers. |
| High | `supplier_discovery/onboarding.py:Application`, `frontend/app/become-a-supplier/page.tsx`, `frontend/lib/trade/discovery.ts` | Supplier onboarding previously had free-text city/address but no country field; the public selling request still accepts arbitrary country text. | Current working tree requires a Pakistan operating-country declaration for onboarding. Non-Pakistani selling requests remain enquiries but no longer enter supplier discovery. Add verified facility address before a supplier is eligible to publish offers. |
| High | `supplier_catalog_intake/workflow.py:publish`, `supplier_discovery/portal.py`, `supplier_stock_monitor/domain.py:eligibility` | Publication checks supplier block status, source quality and row approval, but no canonical verified Pakistan operating-country field exists on every vendor. | Portal company submissions now require country, city and facility address; current portal stock eligibility and matching require an approved Pakistani facility. Legacy matching also requires a Pakistan discovery lead linked to reviewed qualification. Add a canonical facility verification record and require it at catalog publication; existing imported rows should be reclassified rather than deleted. |
| High | `supplier_discovery/workflow.py`, `buyer_discovery/providers.py` | Discovery depends on bounded search, domain filtering and fetched page evidence; directories and social content are not a general bulk data pipeline. | Add approved source connectors with distinct access, retention, rate and evidence policies; pilot the Rust service against existing results. |
| High | `backend/main.py` | Export Quotes and Supplier Portal migrations are not part of startup. | Use one migration authority and prove fresh/install-upgrade paths with disposable databases. |
| Medium | `buyer_discovery/api.py`, `supplier_discovery/api.py` | Session/role/Origin checks differ by route group. | Centralize identity and write protection before exposing new registration and research controls. |
| Medium | `buyer_discovery/jobs.py`, workers in `backend/main.py` | Route background tasks and database polling coexist; recovery differs by module. | Standardize durable jobs, leases, retries, cancellation and idempotency before scaling workers. |
| Medium | Next.js and FastAPI DB modules | Both runtimes write one SQLite file. | Move business writes behind APIs and migrate to PostgreSQL before three-server deployment. |

## Implementation order for discovery

1. Extend the checked-in UN M49 lookup with a maintained alias policy and operator-facing country picker. Current lookup fails closed on unknown values and covers common aliases; review naming changes on each dataset update.
2. Migrate old Pakistan scopes to a disabled state requiring an Admin to choose an eligible country; record the geography policy version on each run and approval.
3. Add buyer segments and bulk quantity evidence; label a benchmark sample covering startups, shops, brands, distributors, manufacturers and false positives.
4. Strengthen Pakistani supplier facility evidence and separate `candidate` from `verified supplier`.
5. Measure baseline lead precision, duplicate rate and source yield; then pilot source-specific Rust connectors.

Do not silently rewrite existing buyer or supplier records. Record the policy version and eligibility decision for each new research run and promotion.
