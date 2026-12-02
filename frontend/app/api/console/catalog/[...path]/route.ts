import { proxyToBackend } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ path: string[] }> };
const forward = (req: Request, ctx: Ctx) => proxyToBackend(req, ctx.params, {
  service: "catalog", prefix: "catalog", auth: "admin", timeoutMs: 20000, identity: "strict",
  identityMessage: { detail: "Catalog backend is outdated or uses a different database. Start both services with the same TRADE_DATA_DIR (or the same TRADE_DEPLOYMENT_ID)." },
  unavailable: { detail: "Catalog backend is unavailable. Start FastAPI and retry.", status: 503 },
});
export const GET = forward;
export const POST = forward;
