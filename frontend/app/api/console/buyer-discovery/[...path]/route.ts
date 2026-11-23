import { NextRequest } from "next/server";
export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return forward(req, ctx.params, "GET"); }
export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return forward(req, ctx.params, "POST"); }
async function forward(req: NextRequest, params: Promise<{ path: string[] }>, method: string) {
  const { path } = await params;
  const root = process.env.BUYER_DISCOVERY_BACKEND_URL ?? "http://127.0.0.1:8000";
  const response = await fetch(`${root}/api/v1/buyer-discovery/${path.join("/")}${new URL(req.url).search}`, { method, headers: req.headers, body: method === "GET" ? undefined : await req.text(), cache: "no-store" });
  return new Response(response.body, { status: response.status, headers: { "content-type": response.headers.get("content-type") ?? "application/json" } });
}
