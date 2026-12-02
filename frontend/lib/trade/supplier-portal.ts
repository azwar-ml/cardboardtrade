import "server-only";
import { cookies } from "next/headers";
import { trustedClientIp } from "./client-ip";

export const supplierCookie = "cp_supplier_session";

export async function portal(path: string, body?: unknown, scope: "admin" | "supplier" | "public" = "supplier") {
  const root = (process.env.AGENTS_API_URL ?? process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const name = scope === "admin" ? "cp_session" : supplierCookie;
  const token = scope === "public" ? undefined : (await cookies()).get(name)?.value;
  // The backend only sees this Next server, so pass the real visitor address (only when we trust it) for per-visitor limits.
  const ip = await trustedClientIp();
  return fetch(`${root}/api/v1/supplier-portal${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(ip ? { "x-cardboard-client-ip": ip } : {}),
      ...(token ? { Cookie: `${name}=${encodeURIComponent(token)}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(30000),
  });
}
