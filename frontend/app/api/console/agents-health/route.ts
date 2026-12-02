import { NextResponse } from "next/server";
import { currentUser } from "@/lib/trade/auth";
import { backendBase } from "@/lib/trade/backend-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/**
 * Backend process health for the AI Control Center: /health (scheduler and worker tasks) and /readyz (workers this
 * process should run). Both are read-only. The answer keeps the real HTTP status so the page can say "not connected"
 * instead of guessing.
 */
async function probe(url: string) {
  try {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(6000) });
    let body: unknown = null;
    try { body = await response.json(); } catch { /* not JSON */ }
    // The console never needs the process id or the deployment fingerprint; don't pass them to every signed-in user.
    if (body && typeof body === "object") { const { process_id: _p, database_fingerprint: _f, ...rest } = body as Record<string, unknown>; void _p; void _f; body = rest; }
    return { reachable: true, status: response.status, body };
  } catch {
    return { reachable: false, status: 0, body: null };
  }
}

export async function GET() {
  const user = await currentUser();
  if (!user) return NextResponse.json({ detail: "Sign in required" }, { status: 401 });
  const base = backendBase("operations");
  const [health, ready] = await Promise.all([probe(`${base}/health`), probe(`${base}/readyz`)]);
  return NextResponse.json({ health, ready }, { headers: { "Cache-Control": "no-store" } });
}
