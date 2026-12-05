import { LAX_SEGMENT, proxyToBackend } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ path: string[] }> };
const forward = (req: Request, ctx: Ctx) => proxyToBackend(req, ctx.params, {
  service: "export-quotes", prefix: "export-quotes", auth: "user", segment: LAX_SEGMENT, forwardOrigin: true,
  unavailable: { detail: "Export Quotes backend is unavailable. Check that the backend service is running, then retry.", status: 502 },
});
export const GET = forward;
export const POST = forward;
