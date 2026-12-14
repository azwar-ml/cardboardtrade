# Security status

Python advisories went from 16 across six packages to **0** in the
clean environment. The full dependency lock resolves for Windows testing and
passes a Linux x86-64 binary-wheel dry run. npm audit reported **5**
after remediation. The clean original lock reported 16, including one critical development advisory and three high entries. Five moderate entries refer to glob and packages that depend on it through ExcelJS. The glob advisory concerns specific ignore-pattern behavior; no affected invocation was identified in the application workbook paths. Upgrading glob across major versions under the current archiver utilities risks incompatible callback behavior. Track the remaining upstream chain for replacement. [Glob advisory](https://github.com/advisories/GHSA-c6wh-w8c3-cv3g)

Controlled regressions cover session hashing/expiry, staff and portal role
denials, account scoping, approved document access, same-origin checks, upload
limits, crawler SSRF and robots protections, workflow state and idempotency.
Exhaustive per-endpoint role coverage, production TLS/origin, production
logging and malware scanner checks remain open. Keep FastAPI off the public
network. Restrict forwarded headers to trusted reverse proxies and exclude
credential-bearing paths, queries, bodies and headers from production logs.

The prior audit identified 164 historical SQLite backup paths. Treat those
objects as potentially sensitive until privately reviewed. Rotate any
credential demonstrated exposed. A path inventory does not establish whether
business records or active secrets were leaked. Git history was preserved.
