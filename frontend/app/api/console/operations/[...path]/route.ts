import { NextRequest, NextResponse } from "next/server";

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const root = process.env.OPERATIONS_BACKEND_URL ?? "http://127.0.0.1:8000";
  const headers = new Headers({ "content-type": "application/json" });
  for (const name of ["cookie", "origin"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const response = await fetch(
      `${root}/api/v1/operations/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`,
      { method: request.method, headers, body: request.method === "POST" ? await request.text() : undefined, cache: "no-store", signal: AbortSignal.timeout(15000) },
    );
    return new NextResponse(response.body, { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return NextResponse.json({ detail: "Operations backend unavailable. Retry when the service is running." }, { status: 502 });
  }
}

export const GET = forward;
export const POST = forward;
