# Individual agent readiness

Authoritative IDs come from `backend/agents/catalog_metadata.py`. The relevant
workload keys, authorization, source limits and worker flags belong in the
backend environment. The model metadata endpoint authenticated successfully
and returned 50 generation-capable models in its response. The supplier and market workloads selected Gemini 3.5 Flash-Lite and counted 17 synthetic input tokens each through the unbilled token endpoint. Generation and model output quality remain unverified because free
generation entitlement for the configured project was not established.

| Agent | Verified in this release | Live gate |
|---|---|---|
| Supplier Discovery | Bounded live search completed | No eligible candidate in this run. Scheduled yield unverified. |
| Supplier Qualification | Deterministic review and mocked Gemini contracts | Model generation and real qualification evidence unverified. |
| Supplier Catalog Intake | Controlled parsing, mapping, review and catalog revision | Optional AI extraction and live Cloudinary unverified. |
| Supplier Stock Monitor | Stock review, simulated and mocked inbound/outbound | Delivery and inbound routing unverified. |
| Buyer Discovery | Live search plus one page retrieval | Zero accepted leads. Scheduled yield unverified. |
| Buyer Intent Signals | Deterministic rules, source versions and approved handoff | Optional model output unverified. |
| Buyer Match Assistant | Current offers, approved needs, shortlist and stale checks | Stable local workflow. Optional AI phrasing unverified. |
| Buyer RFQ Triage | Local upload, extraction, corrections and approval | No external generation required for deterministic processing. |
| Pricing & Margin Guard | Deterministic cost, FX, policy and quote approval tests | Saved 12.1% policy requires a reasoned administrator decision. |
| Policy & Data Guard | Permission, audit and versioned guard tests | Complete route/action coverage and default behavior need sign-off. |
