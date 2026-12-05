# Code graph (graphify)

Last verified: 2026-12-03

[Graphify](https://github.com/Graphify-Labs/graphify) indexes source, SQL schemas and Markdown structure on this machine. The deterministic update uses local parsers. Community names are generated without an AI labeling pass. The graph is a source navigation aid. Framework dispatch, runtime provider selection, dynamic SQL and deployed configuration require separate checks.

## How to build it

Install Graphify in an isolated tool environment. Version 0.9.125 requires Python 3.11.5 or later, independent of the backend environment.

```sh
uv tool install 'graphifyy[sql]==0.9.125'
```

Run from a trusted source tree with the desired exclusions in `.graphifyignore`. For the December 3 refresh, only tracked files were staged. The staging step excluded application data, archives, handoffs, scratch files, environment files and previous graph outputs.

```sh
graph_stage=$(mktemp -d)
git ls-files -z -- . ':(exclude).tmp/**' ':(exclude)graphify-out/**' \
  ':(exclude)frontend/data/**' ':(exclude)docs/archive/**' \
  ':(exclude)deliverables/**' ':(exclude)**/.env*' \
  ':(exclude)tsconfig.tsbuildinfo' ':(exclude)**/*.tsbuildinfo' |
  git checkout-index --stdin -z --prefix="$graph_stage/"
(cd "$graph_stage" && graphify update . --force)
```

This stages index content. Copy the generated artifacts from the staging directory's `graphify-out/` to the repository's `graphify-out/` to use them from the repository root. Git ignores this directory and its generated report.

| File | Use |
|---|---|
| `GRAPH_REPORT.md` | Readable summary, hubs and communities |
| `graph.json` | Full local graph for queries, paths and explanations |
| `graph.html` | Interactive visualization |
| `cache/` | Optional local rebuild cache |

## Useful questions

```sh
graphify explain "backend/core/db.py"
graphify query "how verified inventory reaches buyer matching" --seed "backend/agents/buyer_matching/inventory.py"
graphify section "Business and product"
```

## December 3 refresh

The source baseline was commit `470a229`. The report covers 526 input files and contains 5,485 nodes, 15,112 edges and 252 communities. The graph has source provenance from ten SQL files and 122 Markdown files. Graphify marks approximately 6% of edges as inferred. The HTML shows an aggregated community view and loads its visualization library from a CDN. Use the local JSON and CLI for full node-level navigation.

## What the graph showed on 2026-11-29

- 472 files, 4,321 nodes, 12,151 links, 220 clusters. No import cycles.
- The most-connected function is `connection()` (249 links). It opens the one shared SQLite file. Next are `now()` (125), the frontend `db()` (88), `requireUser()` (82) and the policy check `enforce_action()` (62).
- After the 2026-11-29 changes: 4,601 nodes, 12,372 links, still no import cycles. `connection()` no longer shows in the top list, because it now lives in `backend/core/db.py` and agents reach it through re-exports. **The real coupling hasn't changed.** Every agent still opens the same file.
- What this means: almost every agent opens the same database directly and imports the other agents' code. This is the main reason the agents cannot run on separate servers yet. See [MICROSERVICES_READINESS.md](MICROSERVICES_READINESS.md).

## Source reading map

| Flow | Evidence in the current tree |
|---|---|
| Console proxy to FastAPI | The [matching route](../../frontend/app/api/console/buyer-matching/%5B...path%5D/route.ts) uses [the shared proxy](../../frontend/lib/trade/backend-proxy.ts). [FastAPI composition](../../backend/main.py) mounts routers by enabled service and controls startup and recovery separately. |
| Shared persistence | [Next.js database bootstrap](../../frontend/lib/trade/db.ts) and [Python connection handling](../../backend/core/db.py) resolve the same SQLite database. [Core migrations](../../backend/core/migrate.py) cover most agents. [Export Quotes](../../backend/agents/export_quotes/migration.py) has a separate migration. |
| Supplier evidence to matchable offers | [Supplier portal](../../backend/agents/supplier_discovery/portal.py) gates invitations and verifies stock. [Stock eligibility](../../backend/agents/supplier_stock_monitor/domain.py) checks supplier evidence. [Matching inventory](../../backend/agents/buyer_matching/inventory.py) combines publication, supplier, stock and freshness evidence before treating a catalog offer as verified. |
| Buyer demand to shortlist | [Buyer market policy](../../backend/agents/buyer_discovery/geography.py) gates GCC-6, US and EU-27 buyers. [RFQ review](../../backend/agents/buyer_rfq/review.py) requires approved extraction and an eligible buyer. [Matching intake](../../backend/agents/buyer_matching/api.py) imports reviewed sources and [matching service](../../backend/agents/buyer_matching/service.py) queues and evaluates them. |
| Shortlist to approved quote | [Export Quotes](../../backend/agents/export_quotes/api.py) rechecks the shortlist and verified logistics. [Operations pricing](../../backend/agents/operations/pricing.py) and [profit policy](../../backend/core/profit_policy.py) enforce the owner's 7–12% gross margin band. |

The [December 2 acceptance report](ACCEPTANCE_REPORT_2026-12-02.md) is the most recent dated product evidence reviewed. Its pricing blocker describes the DB at that time. Check the current deployment separately. The report says health output was reduced, while the current [`/health` implementation](../../backend/main.py#L156) returns the process ID and database fingerprint. `/livez` and `/readyz` have separate handlers.

When profiling next, start with the [December 1 benchmark](ACCEPTANCE_REPORT_2026-12-01.md#4-performance-benchmark). Matching and Export Quotes already share inventory reads within a request. The recorded remaining cost was about 3.5 seconds per inventory read at 5,000 products on synthetic data. [Open questions](../OPEN_QUESTIONS.md) track cache scope, stock write-lock duration, Sales access and approval boundaries. PostgreSQL, durable worker leases and the split deployment remain proposed under [D-011](../DECISIONS.md).
