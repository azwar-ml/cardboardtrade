# Code graph (graphify)

Last verified: 2026-11-29

We use [graphify](https://github.com/safishamsi/graphify) to build a map of the code. It reads the source with tree-sitter on this machine. Building the code graph makes **no AI calls and sends no code anywhere**.

## How to build it

graphify needs Python 3.10 or newer. The backend stays on 3.9, so install graphify in its own virtual environment, outside `backend/.venv`:

```powershell
py -3.12 -m venv $env:USERPROFILE\.graphify-venv
& $env:USERPROFILE\.graphify-venv\Scripts\python -m pip install graphifyy
& $env:USERPROFILE\.graphify-venv\Scripts\graphify update . --force   # from the repo root
```

Output goes to `graphify-out/`:

| File | What it is | In git? |
|---|---|---|
| `GRAPH_REPORT.md` | Readable summary: most-connected functions, clusters, import cycles | Yes |
| `graph.json` | The full graph, for `graphify query`, `graphify path`, `graphify explain` | No (large, rebuild it) |
| `graph.html` | Interactive view, open it in a browser | No |
| `cache/` | Speeds up rebuilds | No |

`.graphifyignore` keeps build output, `.bak` files, `node_modules`, `.tmp/`, the data folder and the archive out of the graph.

## Useful questions

```powershell
graphify explain "connection"                    # who uses the shared database connection
graphify path "match.ts" "eligible_stock"        # how two parts of the code are linked
```

## What the graph showed on 2026-11-29

- 472 files, 4,321 nodes, 12,151 links, 220 clusters. No import cycles.
- The most-connected function is `connection()` (249 links). It opens the one shared SQLite file. Next are `now()` (125), the frontend `db()` (88), `requireUser()` (82) and the policy check `enforce_action()` (62).
- After the 2026-11-29 changes: 4,601 nodes, 12,372 links, still no import cycles. `connection()` no longer shows in the top list, because it now lives in `backend/core/db.py` and agents reach it through re-exports. **The real coupling hasn't changed.** Every agent still opens the same file.
- What this means: almost every agent opens the same database directly and imports the other agents' code. This is the main reason the agents cannot run on separate servers yet. See [MICROSERVICES_READINESS.md](MICROSERVICES_READINESS.md).
