# Operations technical design

Reviewed before this implementation pass. The repository already contains the initial Operations dashboards, schema, pricing engine and read-only compliance scan.

| Component | Installed version |
|---|---|
| Python / SQLite (Python runtime) | 3.9.13 / 3.37.2 |
| FastAPI / Pydantic / Uvicorn | 0.128.8 / 2.11.10 / 0.39.0 |
| LangGraph / google-genai / HTTPX / pytest | 0.6.11 / 1.47.0 / 0.28.1 / 8.4.2 |
| Node / Next.js / React / TypeScript | 24.13.0 / 16.4.6 / 19.1.0 / 5.9.3 |
| better-sqlite3 / Playwright | 11.10.0 / 1.65.0 |

Reuse the discovery Admin dependency, shared SQLite transaction helper, existing Ops policy, evaluation, decision and audit records, matching shortlist validation, and verified inventory eligibility rules. Existing Email Operations uses separate draft revision and send-attempt checks. No structured quote revision is currently bound to that send path. No new dependencies or OPA service are needed.

Pricing uses Decimal. Gross margin equals (selling revenue minus landed cost) divided by selling revenue times 100. Markup uses landed cost as the denominator. Landed cost combines authenticated stock cost, provided freight, and evidenced additional charges. Duration, currency and unit checks and the saved Admin policy must precede disposition. Review applies to an exact evaluation and source version.

Add an Admin-only quote authorization action under POST /api/v1/operations/pricing/evaluations/{id}/authorize. Reuse the typed pricing request and add a typed authorization response. Inside one immediate transaction recheck pricing policy, approved complete shortlist, inventory evidence and the exact saved evaluation. Record the deterministic Policy & Data Guard decision before returning authorization or conflict. Record denied authenticated actions, bind approvals to the evaluating policy version, and deduplicate exact retries. This is a structured internal authorization record. Email draft release and transport have their own exact-revision contract.

Matching uses LangGraph for retrieval and optional explanation. Keep the synchronous pricing and authorization path inside a single database transaction. A graph or checkpoint provides little benefit for these bounded checks. The existing qualification Gemini adapter resolves configured GEMINI_MODEL against Flash-Lite generateContent support and verified model metadata, using GEMINI_API_VERSION and named credentials. Its JSON structured response helper is reusable for optional evidence-ID selection in an authorized explanation workload. This pass keeps AI disabled for Operations and renders deterministic facts. Any later optional explanation must use the existing quota and provider boundary and have no access to approval transitions.

Use the existing Operations tables and correlation IDs. No additive DDL is necessary for this contract. For PostgreSQL retain JSON semantics, exact Decimal strings and uniqueness keys, replace SQLite immediate writes with row locks or serializable transactions, and keep the policy check and authorization write atomic.

Verification plan: isolated FastAPI and SQLite tests for role gates, policy version changes, expired or stale inputs, incomplete allocations, explicit review and retry. Rerun the backend suite and frontend checks. Exercise read-only dashboard and route behavior against the normal localhost instance after a recovery-mode restart. Canonical authorization stays untouched during fixtures.

The local adapter reported GEMINI_MODEL unset and API version v1beta. No model discovery or generateContent call ran during this check. The implemented quote rule requires an explicit Allow or Block in the Compliance policy. Existing scan-only policy versions remain readable and fail closed for quote authorization. The current single-line quote schema deliberately blocks multi-allocation shortlist authorization until every line can be represented and evaluated together.
