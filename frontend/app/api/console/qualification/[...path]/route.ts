import { proxyToBackend } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ path: string[] }> };
const forward = (req: Request, ctx: Ctx) => proxyToBackend(req, ctx.params, {
  service: "qualification", prefix: "qualification", auth: "admin", timeoutMs: 15000, identity: "lenient",
  identityMessage: { detail: "Qualification is connected to a different database. Restart both services with start-local.ps1 so they share the existing records.", code: "QUALIFICATION_DATABASE_MISMATCH" },
  unavailable: { detail: "Supplier Qualification is offline. Start both services with .\\start-local.ps1, then select Retry.", code: "QUALIFICATION_OFFLINE", status: 503 },
  inspect: ({ response, identity, path, base }) => {
    const fail = (detail: string, code: string) => Response.json({ detail, code }, { status: 503, headers: { "Cache-Control": "no-store" } });
    if (response.status === 404 && path.length === 1 && ["summary", "suppliers", "jobs"].includes(path[0])) {
      return fail(`The backend at ${new URL(base).origin} does not provide Supplier Qualification (HTTP 404). Stop the old demo backend and start backend/.venv/Scripts/python.exe backend/run.py on port 8000.`, "QUALIFICATION_ROUTES_MISSING");
    }
    if (response.status === 401) return fail("The backend could not validate your Admin session. Set the same absolute TRADE_DATA_DIR for Next.js and FastAPI, then sign in again.", "QUALIFICATION_SESSION_MISMATCH");
    if (response.ok && !identity) return fail("The service on port 8000 is outdated. Restart both services with start-local.ps1, then Retry.", "QUALIFICATION_INSTANCE_UNVERIFIED");
    return null;
  },
});
export const GET = forward;
export const POST = forward;
