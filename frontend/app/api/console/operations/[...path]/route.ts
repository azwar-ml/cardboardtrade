import { LAX_SEGMENT, proxyToBackend } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ path: string[] }> };
const forward = (req: Request, ctx: Ctx) => proxyToBackend(req, ctx.params, {
  service: "operations", prefix: "operations", auth: "user", segment: LAX_SEGMENT,
  forwardOrigin: true,
  timeoutMs: 15000,
  unavailable: { detail: "Operations backend unavailable. Retry when the service is running.", status: 502 },
});
export const GET = forward;
export const POST = forward;
