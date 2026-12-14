# Live integration results

| Service | Observed | Remaining evidence |
|---|---|---|
| SerpApi | Account HTTP 200 and verified free plan. Two bounded searches executed. | Sustained lead yield and site-specific historical failures. |
| Supplier discovery | Completed. 11 skipped attempt records, zero accepted. | Successful eligible supplier extraction with a controlled source. |
| Buyer discovery | Completed with warnings. One page retrieved, zero accepted. | Evidence-backed accepted buyer on authorized scope. |
| Gemini | Models HTTP 200, 50 generation-capable entries. Two enabled workloads each counted 17 synthetic input tokens. Zero generations. | Confirm free project entitlement before generation. Output tokens and generation cost unmeasured. |
| Resend | Domains HTTP 200, two verified domains. | Approved internal recipient, confirmed free allowance for sending, sender alignment, delivered event and inbound routing. |
| Cloudinary | Free plan and allowance verified. Private synthetic archives round-tripped byte-for-byte, unsigned requests were denied and test objects deleted. | Target-account verification and operating policy for real documents. |

This run used synthetic trading records and excluded commercially binding
activity. See [agent readiness](AI_AGENT_CONFIGURATION.md) and
[scraper configuration](SCRAPER_CONFIGURATION.md) for the boundaries.
