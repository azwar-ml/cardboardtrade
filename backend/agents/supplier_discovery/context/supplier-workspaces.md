# Supplier workspaces (admin)

> Last verified against code: 2026-12-02

## What it does
Admin pages for the supplier side: enquiries, invitations, verification, verified inventory, directory and supplier profile. The pages call the backend through `frontend/lib/trade/supplier-workspace.ts`. If the backend fails, the page shows the real status and reason with a Retry link, never an empty list.

## Backend
Code is in `workspace.py` (same router as `portal.py`, prefix `/api/v1/supplier-portal`) and `onboarding.py` (prefix `/api/v1/supplier-onboarding`). All of these are admin only.

| Route | Use |
|---|---|
| `GET /supplier-onboarding/applications` | List with `q`, `status`, `assigned`, `page`; returns counts |
| `GET /supplier-onboarding/applications/{id}` | Application, history with names, duplicate matches, linked supplier, latest invitation, reviewers |
| `POST .../applications/{id}/review` | Actions: Under initial review, Contacted, More information requested, Changes requested, Approved, Rejected, Note, Assign to me. Reason required |
| `POST .../applications/{id}/assign` | Set or clear the reviewer (active admins only) |
| `GET /admin/invitations`, `/admin/invitations/{id}` | List (filters `q`, `state`) and delivery history |
| `GET /admin/invitations/eligible` | Approved applications and active suppliers, each with its blocker from `invite_blockers` (D-007). Opened accounts no longer count |
| `POST /admin/invitations/preview`, `POST /admin/invitations` | Preview without writing; send (opens the account if needed, then sends) |
| `GET /admin/verification` | Queue by `kind`, `status`, `q`, `assigned` |
| `GET /admin/records/{id}`, `POST /admin/records/{id}/assign` | Evidence detail with checks and history; reviewer assignment |
| `GET /admin/inventory` | Verified lots with filters `q`, `vendor_id`, `category`, `freshness`, `min_qty`, `currency`, `sort` |
| `GET /admin/directory`, `GET /admin/vendors/{id}/profile` | Directory and profile |
| `GET /admin/files/{revision}?inline=true` | Sandboxed PDF preview (admin only) |

Decisions still go through `POST /admin/vendors/{id}/review`. That keeps the Operations policy check. Nothing in the workspace verifies by itself.

## Rules worth knowing
- Invitation states: pending, sent, delivered, delayed, failed, accepted, expired, revoked. Resend revokes the previous link.
- Who can be invited is decided in one place, `portal.invite_blockers` (D-007). An admin approval and evidence of a Pakistani location are both needed. Both send endpoints and the preview use it.
- Delivery: `SUPPLIER_EMAIL_MODE` unset with `STOCK_EMAIL_MODE=mock` writes a `.eml` into `outbox/stock-monitor` next to the database. `test` skips delivery. `resend` is the only live mode and needs SEND LIVE per send.
- Verified stock means (`portal.eligible_stock`, D-006): the company and a document approved by an admin, the product and the stock lot approved, approval matches the current company and product versions, a verified email, a non-suspended account, a Pakistani facility address, ready stock, quantity and price above zero, price valid today, confirmed in the last 7 days.
- The directory loads all suppliers and filters in Python. That is fine for hundreds of suppliers; move to SQL paging if it grows to many thousands.
- Table `supplier_review_assignments` is new. Run `python -m agents.supplier_discovery.portal_migration --database <trade.db>` once. Without it the queue works and assignment returns a clear 503.

## Tests
`backend/tests/test_supplier_workspace_flow.py`, plus `test_supplier_portal.py`, `test_supplier_onboarding.py`.

## Structured product and stock fields, approval fill (2026-12-02)
- Product records accept optional `length`, `width`, `height`, `dim_unit` (mm, cm, in), `board_build`, `flute`, `ply`, `gsm`, `material`, `category`. The size is also saved as `length_mm`, `width_mm`, `height_mm`.
- Stock records accept optional `unit` (pieces, bundles, kg, tonnes; default pieces), `weight_kg` with `weight_basis` (per_unit or per_1000), `cbm_per_1000`, plus the existing lead time, currency and warehouse. A stock lot needs carton size or CBM per 1000.
- Old payloads without these fields still load. Verified inventory (`enrich` in `workspace.py`) uses the structured value first and only reads GSM, ply, board build, flute and size from old free text when the structured value is blank. `spec_source` says which was used. CBM comes from CBM per 1000, else carton size for pieces; it is 0 for kg, tonnes and bundles.
- Approving a company copies its city and facility address into the vendor row only where the vendor field is blank, and writes an audit entry. It never overwrites.
- The record detail response adds `title` and `status` to the related company, product and documents.
- Test: `backend/tests/test_supplier_structured_fields.py`. Last verified 2026-12-02.
