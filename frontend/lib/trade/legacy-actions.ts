import "server-only";

import { createHash } from "node:crypto";
import path from "node:path";
import { cookies } from "next/headers";
import { DATA_DIR } from "./db";

export function recordVersion(value: unknown) {
  return createHash("sha256").update(JSON.stringify(value)).digest("hex");
}

export async function saveLegacy(resource: string, payload: object): Promise<string | null> {
  const token = (await cookies()).get("cp_session")?.value;
  if (!token) return "Sign in before saving.";
  const database = createHash("sha256").update(path.join(DATA_DIR, "trade.db").replaceAll("\\", "/").toLowerCase()).digest("hex");
  try {
    const response = await fetch(`${process.env.AGENTS_API_URL ?? "http://127.0.0.1:8000"}/api/v1/operations/legacy/${resource}`, {
      method: "POST", cache: "no-store", signal: AbortSignal.timeout(15000),
      headers: { "Content-Type": "application/json", Cookie: `cp_session=${token}`, "X-Expected-Trade-Database": database },
      body: JSON.stringify(payload),
    });
    if (response.headers.get("X-Trade-Database") !== database) return "The console and policy backend database could not be verified.";
    const result = await response.json();
    if (response.ok) return null;
    const detail = result.detail;
    if (typeof detail === "string") return detail;
    if (typeof detail?.message === "string") return detail.evaluation_id ? `${detail.message}. Review case #${detail.evaluation_id} in Policy & Data Guard.` : detail.message;
    return response.status === 422 ? "Check the submitted fields and try again." : "The policy backend rejected this change.";
  } catch {
    return "The policy backend is unavailable. Refresh to check the saved state.";
  }
}
