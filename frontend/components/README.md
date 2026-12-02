# Components

> Marketing site components, console components and shared UI.
> Last verified against code: 2026-12-02

## Marketing components (`components/`)
These build the public page `app/page.tsx` in this order: `Header`, `Hero`, `ProductMarquee`, `ModernTouch`, `Comparison`, `BuyerSeller`, `Products`, `SmartMatching`, `ExportMap`, `Faq`, `ContactForm`, `Footer`.
| File | What it does |
|---|---|
| `Header.tsx`, `Footer.tsx` | Top bar and page footer |
| `Hero.tsx` | Top banner |
| `ProductMarquee.tsx` | Scrolling product strip |
| `ModernTouch.tsx` | "Modern touch" section |
| `Comparison.tsx` | Comparison section |
| `BuyerSeller.tsx` | Buyer and seller section |
| `Products.tsx` | Product list |
| `SmartMatching.tsx` | Matching explainer |
| `ExportMap.tsx` | Export map section (the world dots data is in `lib/worldDots.json`) |
| `Faq.tsx` | Questions and answers |
| `ContactForm.tsx` | Enquiry form (posts to `/api/request`, per the route's role) |
| `Logo.tsx`, `Reveal.tsx`, `SectionHead.tsx` | Small shared pieces for the marketing site |

All marketing words live in `lib/content.ts`. It exports items such as `site`, `nav`, `hero`, `promise`, `modern` and `comparison`. Change copy there, not in the components.

## Console components (`components/console/`)
Agent dashboards (see `app/console/README.md` for which agent uses which):
`SupplierDiscovery`, `SupplierQualification`, `SupplierCatalogIntake`, `SupplierStockMonitor`, `BuyerDiscoveryManager`, `RFQReviewDashboard`, `BuyerIntentDashboard`, `BuyerMatchDashboard`, `OperationsDashboard`, `EmailOperationsDashboard`, `AgentOverview`.

Helpers for those dashboards: `AgentConnectionBadge`, `BuyerResearchReadiness`, `SupplierPublicEvidence`, `ExportQuotes`, `EmailDrafts`.

Trade workflow pieces (used by the upload, inventory and sendout pages): `UploadForm`, `ListingPicker`, `BuyerPicker`, `SendButton`, `CatalogInventory`.

The old, unused `BuyerDiscovery.tsx` and `BuyerRFQDashboard.tsx` were deleted on 2026-11-29.

## Shared console UI
| File | What it does |
|---|---|
| `ui.tsx` | Shared bits: `PageHead`, `Panel`, `Pill`, `statusTone`, `Stat`, `Th`, `Td`, and format helpers `fmtInt`, `fmtDate`, `fmtDateTime` |
| `ui.tsx` also has | `LoadingSkeleton` (grey bars while a dashboard loads; added 2026-12-01) |
| `Sidebar.tsx` | Left menu. The active item follows the path AND the query string (so "Pending Product Approvals" and "Verification Center" never both light up). On a phone it is a collapsible menu. |
| `AgentStatusPanel.tsx` | Status block above every agent dashboard: backend connection, setup, worker, execution, waiting reviews, last failure, related records. Reads real data only. |
| `AgentOverview.tsx` | AI Control Center cards. Shows the same facts per agent. "Not connected", "never run" and "failed" are different labels. |
| `Steps.tsx` | Step bar for the four-step sendout flow |
| `ListingPicker.tsx`, `BuyerPicker.tsx` | Selection tables used in the sendout steps |
| `RetryButton.tsx` | A real "Retry" button for error boxes. It re-runs the page load with `router.refresh()`. Used by `ErrorState` in `workspace.tsx`. Added 2026-12-02 |
| `ProfitPolicyForm.tsx` | The owner margin policy on the admin pricing page. Read-only since 2026-12-02 (D-009): it shows the 7-12% band and a small calculator, with no save |

Most dashboards are client components. They call `/api/console/<agent>/...` with `fetch`.

## Rules added 2026-12-01
- No invented numbers. `lib/trade/agents.ts` holds only fixed facts. Status comes from `lib/trade/agent-status.ts`.
- Dashboards call the backend through `lib/trade/client-api.ts` (`apiJson`). Errors read "Error 503: reason" or "Not connected: ...", never "no data".
- The public homepage samples (vendor fit in `ModernTouch.tsx`, the extracted spec in `SmartMatching.tsx`) carry an "Illustrative example" label.

## Known gaps
- The exact behaviour of each dashboard is not described here. Read the component.
- `PricingNotes` (policy note, FX warning, CFR estimate note, volume footnote), `ProfitPolicyForm` (admin pricing policy form with live example), and a rebuilt `ExportQuotes` (forms, blockers, approve or reject, audit history).