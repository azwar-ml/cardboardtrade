# Frontend (marketing site and operator console)

> One Next.js app. It has the public website and the staff console. It also reads and writes the shared SQLite database.
> Last verified against code: 2026-11-29

## What it does
The public site (`/`) shows the company and takes enquiries. The console (`/console`) is for staff. They upload supplier stock lists, match buyers, send offers and watch the AI agents. The console reads and writes the shared SQLite file `data/trade.db` directly. For the AI agents it calls the FastAPI backend (port 8000) through proxy routes.

## Stack
| Part | Version or note |
|---|---|
| Next.js | `^16.4.6`, dev server uses Turbopack |
| React | 19.1.0 |
| TypeScript | 5 |
| Tailwind CSS | v4 (through `@tailwindcss/postcss`) |
| better-sqlite3 | `^11.10.0`, the database driver |
| exceljs | reads and writes Excel files |
| nodemailer | builds email files (see `lib/trade/context/sendouts-mail.md`) |
| motion | animations |
| lucide-react | icons |
| playwright | browser QA scripts |

## Warning: this is not the Next.js you know
`frontend/AGENTS.md` says this Next.js version has breaking changes. Before you write any Next code, read the guides in `node_modules/next/dist/docs/`. Heed deprecation notices. `next dev` writes and re-adds that block in `AGENTS.md` by itself. If you delete it, it comes back.

## Commands
Run these from the `frontend/` folder.
| Command | What it does |
|---|---|
| `npm run dev` | Starts `next dev --turbopack` |
| `npm run build` | Runs `scripts/console-build.mjs` (see below) |
| `node scripts/console-build.mjs --check` | Checks if the existing build matches the current source. Exit code 0 means yes. |
| `npm start` | Starts `next start` |
| `npm run lint` | Runs ESLint |
| `npx tsc --noEmit` | Type check. There is no `typecheck` script. |
| `npm run migrate` | Runs `python ../backend/migrate_sqlite.py data/trade.db` |
| `npm run qa:browser` | Runs `scripts/regression-browser.mjs` |
| `npm run qa:discovery` | Runs `scripts/discovery-browser.mjs` |
| `npm run qa:discovery-integration` | Runs `scripts/discovery-integration-browser.mjs` |
| `npm run qa:automatic-discovery` | Runs `scripts/automatic-discovery-browser.mjs` |
| `npm run video` | Runs `video/render.mjs` |
| `npm run video:audio` | Runs `video/audio.mjs` |

### What `npm run build` really does
`scripts/console-build.mjs` runs `next build`. Then it writes `console-build.json` into the build folder. That file holds the build id and a SHA-256 "source fingerprint". The fingerprint covers `app`, `components`, `lib`, `public`, and a few config files. With `--check`, the script compares the saved fingerprint to the current source. If a build fails, the old proof file is deleted first. The build folder is `.next` by default. The env vars `STOCK_QA_DIST_DIR` or `CATALOG_QA_DIST_DIR` can pick a `.next-*` folder instead.

## Folder map
| Folder | What is in it |
|---|---|
| `app/` | Pages and routes. `app/page.tsx` is the marketing page. See `app/console/README.md`. |
| `app/api/request/` | Website enquiry form handler. It saves enquiries to SQLite. |
| `app/api/console/` | Console API routes and proxies to the backend. |
| `components/` | Marketing components. `components/console/` has the console ones. See `components/README.md`. |
| `lib/content.ts` | Marketing text. |
| `lib/trade/` | Server-side console logic. See `lib/trade/README.md`. |
| `data/` | Business data (gitignored): `trade.db`, `files/`, `outbox/`. Do not open or commit it. |
| `scripts/` | About 50 Playwright and Node QA scripts, plus `console-build.mjs`. |
| `public/` | Images, logos and videos. |
| `video/` | Scripts and files for the promo film. |

## Settings (env vars)
| Name | What it controls |
|---|---|
| `CONSOLE_ADMIN_PASSWORD` | Password for the first Super Admin when the users table is empty. Configure it before the first login. |
| `CONSOLE_ADMIN_EMAIL` | Optional first Super Admin email. Defaults to `admin@cardboardpackage.com`. Other staff accounts are created in Users & Roles. |
| `TRADE_DATA_DIR` | Where the data folder lives. Default `data` (inside `frontend/`). |
| `TRADE_DEPLOYMENT_ID` | Optional. A name for this deployment, the same string on both the frontend and the backend. When set, the "same database" check compares the SHA-256 of this string instead of the local file path. Needed when the frontend and backend run on different machines or paths. |
| `MAIL_FROM` | "From" address on email files. Default `trade@cardboardpackage.com`. |
| `BACKEND_URL_<SERVICE>` | FastAPI address for one proxy, for example `BACKEND_URL_STOCK`, `BACKEND_URL_CATALOG`, `BACKEND_URL_DISCOVERY`, `BACKEND_URL_QUALIFICATION`, `BACKEND_URL_BUYER_DISCOVERY`, `BACKEND_URL_BUYER_INTENT`, `BACKEND_URL_BUYER_MATCHING`, `BACKEND_URL_BUYER_RFQ`, `BACKEND_URL_EXPORT_QUOTES`, `BACKEND_URL_OPERATIONS`. Checked first. |
| `BACKEND_URL` | Default FastAPI address for every proxy that has no more specific setting. |
| `AGENTS_API_URL` | Older name, still works: catalog, discovery, qualification and stock proxies, and `legacy-actions.ts`. |
| `BUYER_DISCOVERY_BACKEND_URL` | Older name, still works: buyer-discovery and export-quotes proxies. |
| `BUYER_INTENT_BACKEND_URL` | Older name, still works: buyer-intent proxy. |
| `BUYER_MATCH_BACKEND_URL` | Older name, still works: buyer-matching proxy. |
| `OPERATIONS_BACKEND_URL` | Older name, still works: operations proxy. |

Order of lookup for a proxy: `BACKEND_URL_<SERVICE>`, then its older name, then `BACKEND_URL`, then `http://127.0.0.1:8000`.

All backend addresses default to `http://127.0.0.1:8000`. Never put real passwords in docs or commits.

## The backend proxy pattern

Each agent has a route like `app/api/console/<agent>/[...path]/route.ts`. The browser calls it on the Next.js server. The route forwards the call to `http://127.0.0.1:8000/api/v1/<agent>/<path>` and passes the `cp_session` cookie. The backend checks that cookie against the same database. All proxies share one helper, `lib/trade/backend-proxy.ts`. It checks sign-in (and the admin role for stock, catalog, discovery and qualification), checks the request origin, limits each path piece to safe characters, forwards only a short list of headers, caps uploads at 22 MB, and returns a JSON 502 or 503 if the backend is down. Details are in `app/console/README.md`.

## Public enquiry uploads

`POST /api/request` accepts up to eight attachments at 10 MiB each, with an 81 MiB request cap that includes form fields and multipart overhead. It checks attachment types before creating a directory. A failed write or database save cleans up files from that submission. Successful records keep the existing enquiry and supplier intake links.

The local SQLite limit is 60 requests per 15-minute window across the form. With a trusted proxy configured through `TRUSTED_PROXY_HOPS`, each visitor can make up to six requests per window. Without a trusted address the shared limit applies. A 429 response includes `Retry-After`.

To run the integration regression, build the frontend, then run `ENQUIRY_QA_SOURCE_DB=/absolute/path/to/staging/trade.db node --test scripts/enquiry-request.test.mjs` from `frontend/`. The test makes and removes its own disposable copy, uses loopback, disables providers and mocks email.

## Related docs
- `app/console/README.md` for pages and proxies
- `components/README.md` for components
- `lib/trade/README.md` for server logic

## Known gaps
- `npm run migrate` points at `backend/migrate_sqlite.py`. This doc did not check that file.
- Whether the QA scripts still pass is unclear. They were not run.

The public quote form includes an optional rotatable 3D box preview. Once selected, enter three whole-number dimensions from 1 to 10,000 mm. The server saves them with the enquiry for staff review. The buyer can submit the form before receiving a workspace invitation.
