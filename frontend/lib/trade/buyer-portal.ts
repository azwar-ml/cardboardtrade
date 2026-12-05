import "server-only";
import { cookies } from "next/headers";
import { trustedClientIp } from "./client-ip";

export const buyerCookie = "cp_buyer_session";

export async function buyerPortal(path: string, method = "GET", body?: unknown) {
  const backend = (process.env.AGENTS_API_URL ?? process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const token = (await cookies()).get(buyerCookie)?.value;
  const ip = await trustedClientIp();
  return fetch(`${backend}/api/v1/buyer-portal${path}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(ip ? { "x-cardboard-client-ip": ip } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
}
