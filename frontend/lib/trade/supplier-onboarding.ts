import "server-only";
import { cookies } from "next/headers";
import { trustedClientIp } from "./client-ip";

export async function supplierOnboarding(path: string, body?: unknown, admin = true) {
  const root = process.env.AGENTS_API_URL ?? process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  const session = admin ? (await cookies()).get("cp_session") : undefined;
  const ip = await trustedClientIp();
  return fetch(`${root.replace(/\/$/, "")}/api/v1/supplier-onboarding${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(ip ? { "x-cardboard-client-ip": ip } : {}),
      ...(session ? { Cookie: `cp_session=${encodeURIComponent(session.value)}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
}
