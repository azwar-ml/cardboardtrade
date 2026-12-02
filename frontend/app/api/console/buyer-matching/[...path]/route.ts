import { LAX_SEGMENT, proxyToBackend } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ path: string[] }> };
const forward = (req: Request, ctx: Ctx) => proxyToBackend(req, ctx.params, {
  service: "buyer-matching", prefix: "buyer-matching", auth: "user", segment: LAX_SEGMENT,
  unavailable: { detail: "Buyer Matching backend is unavailable. Check that the backend service is running, then retry.", status: 502 },
});
export const GET = forward;
export const POST = forward;
