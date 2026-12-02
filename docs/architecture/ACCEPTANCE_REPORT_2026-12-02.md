# Product completion acceptance — 2026-12-02

> Scope: complete the supplier-to-buyer product locally under the owner decisions of 2026-12-02 (D-006 to D-012). All QA ran on isolated copies of the database, with `CARDBOARD_DISABLE_PROVIDERS=1` and mock email. The canonical `frontend/data/trade.db` was only read.

## 1. Owner decisions applied

| Decision | Rule | Enforced in |
|---|---|---|
| D-006 | Portal stock counts as verified only after an admin approves **both** the company review and the document review. The account email must be verified (required, but never enough alone), the facility must be Pakistani, and the supplier must be active. Company, product and stock approvals stay separate. | `supplier_stock_monitor/domain.py` `eligibility(portal_stock=True)`, `portal.eligible_stock` |
| D-007 | Only admin-approved Pakistani suppliers can be invited. | `portal.invite_blockers`, both invite endpoints, preview, eligible list |
| D-008 | Suppliers are verified Pakistani companies. Buyers are in GCC-6, the USA and the EU-27. Everything else is outside, including unknown countries. | `geography.buyer_market` / `geography.ts buyerMarket`, used at every buyer gate |
| D-009 | Gross margin of 7–12% after all door-to-door costs, the same rule in the frontend and the backend, and not editable in the app. | `core/profit_policy`, `operations/pricing.band_findings`, `export_quotes/api`, `pricing-math.ts` |
| D-010 | An approvable quote must be DAP, DPU or DDP. The verified logistics quote carries the final delivery, plus customs and duties on DDP. | `export_quotes/api.door_to_door_blockers` |
| D-011 | PostgreSQL is the target, after the product is finished locally, then hosting on three servers. | docs only (no new infrastructure this phase) |
| D-012 | Every existing admin approval stays. All final deals are admin-approved, so large orders are covered. | unchanged review endpoints |

## 2. Feature status

| Module | Status | Evidence |
|---|---|---|
| Supplier Invitations | Working: eligibility, preview, mock send, resend, revoke, D-007 blockers | browser E1–E2; `test_supplier_workspace_flow`, `test_supplier_portal` |
| Verification Center | Working: queue, detail, separate company, document, product and stock decisions | 12-01/12-02 browser runs; overflow fixed at 390 px |
| Supplier Portal | Working: register, login, records, uploads, review history | portal tests; browser (QA supplier) |
| Verified Virtual Inventory | Working: portal lot shown as verified, 20,000 pcs | browser A1 (12-02 morning) |
| Buyer directory and enquiries | Working: D-008 labels and filters | browser A |
| Buyer matching | Working: country-based delivery rule, material families, requirement revision, readable shortlists | browser B (Hamburg Exact Compatible, Karachi rejected, RFQ kraft passes) |
| Export quotes | Working: door-to-door blockers, margin band, approval with every blocker cleared | browser D (CFR blocked; DAP quote approved; 8500 ÷ 0.9 = 9444.45 shown) |
| Admin pricing | Working: read-only owner policy and calculator; margin % limited to 7–12 | browser C |
| Agent dashboards and health | Working: real status; providers off in QA | route sweep |
| Error states | Working: real error text and a Retry button | browser G |

Pages that are still only partly implemented or demo-backed are listed in §6.

## 3. Test results (2026-12-02)

| Check | Result |
|---|---|
| Backend `pytest tests` | 669 passed in the full run. The one failing test had a stale expected value (`test_alternative_sourcing`). It was fixed and passed 8/8. The matching suite reran 55/55 after the final wording change. |
| Frontend `npx tsc --noEmit` | clean |
| Frontend `npm run lint` | clean |
| `node --test scripts/pricing-math.test.mjs` | 7/7 |
| Production build (`next build`, into a separate dist folder) | passed |
| Browser acceptance A–G (fresh isolated copy) | all PASS |
| Route sweep: 56 routes × admin 1440, admin 390, sales 1440 | no regressions; 5 overflow issues fixed (now 0 px) |

Screenshots are in the session scratchpad: `shots-final/`, `shots-ui2/`, `shots-acc/`.

## 4. Database preservation

- The live DB was read-only throughout: 118 tables, 869 rows, `integrity_check` ok, 0 foreign-key violations. That is identical to the morning baseline. All 12 existing backups are present.
- **Supplier-portal top-up migration rehearsal** (isolated copy). It adds 1 empty table (`supplier_review_assignments`). The rehearsal showed:
  - 0 changed rows in the 118 existing tables and 0 altered schema objects;
  - the backup is identical to the original;
  - a second run is a no-op;
  - restoring the backup gives a copy identical to the original;
  - dropping the new table gives a copy identical to the original.

## 5. Security checks done this phase

- Invitations need admin approval plus Pakistan evidence.
- Sales users can't see buyer quotes or history, and get 403 on sourcing leads.
- Alternative sourcing counts a verified offer only if it comes from a supplier linked to that request.
- Health output no longer shows process IDs or fingerprints.
- A blank provider env var now really disables providers.
- Sales-role route gating was verified in the browser.

## 6. Remaining blockers (genuine)

1. ~~Canonical portal migration~~: **done 13:28 with owner approval.** 119 tables, 869 rows, no lost rows, integrity ok.
2. **The live Operations pricing policy minimum is 12.1%**, outside the 7–12% band. Live sales quotes will show a blocker until an admin publishes a corrected policy (Operations → pricing policy, minimum between 7 and 12).
3. ~~Live app on older code~~: **restarted on today's code 13:28** ([RESTART_PROCEDURE.md](../../deploy/RESTART_PROCEDURE.md)).
4. **The live DB has no genuine buyers or suppliers.** All 30 buyers are demo buyers, and no genuine supplier has gone through the portal yet. The flows were proven with QA data on copies.
5. **Still partial or demo-backed:**
   - console home and inventory (demo lots);
   - marketing site form;
   - supplier-side pages: they render and log in, but were not exercised end to end with a real supplier;
   - discovery and qualification agents: they need live provider authorization.
6. **Open questions not settled by the owner decisions:**
   - OQ-049: can sales users see supplier names and costs?
   - OQ-050: can sales users send sendouts without admin review?
   - OQ-030: four-eyes check on export records.
   - OQ-051: carton volume formula on price lists.
   - The platform items OQ-001 to OQ-046 (PostgreSQL stage, job leases, and so on) belong to hosting, after local completion (D-011).
