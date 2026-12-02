/*
 * Shared fetch helper for console dashboards that run in the browser.
 * It always keeps the real HTTP status and the backend's own "detail" text, so a dashboard can say
 * "Error 503: <reason>" instead of "no data". A network failure is status 0 ("Not connected").
 */
export class ApiFailure extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.name = "ApiFailure"; this.status = status; }
}

function detailText(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) return detail.trim().slice(0, 400);
  if (Array.isArray(detail)) { const text = detail.map((e) => (e && typeof e === "object" && "msg" in e ? String((e as { msg: unknown }).msg) : "")).filter(Boolean).join(". "); return text || null; }
  return null;
}

export async function apiJson<T>(url: string, init: RequestInit = {}, timeoutMs = 25000): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(timeoutMs), ...init });
  } catch (e) {
    const timeout = e instanceof DOMException && (e.name === "TimeoutError" || e.name === "AbortError");
    throw new ApiFailure(timeout ? "Not connected: the backend did not answer in time. Check that it is running, then retry." : "Not connected: the website could not reach the backend. Check that it is running, then retry.", 0);
  }
  let data: unknown = null;
  try { data = await response.json(); } catch { /* not JSON */ }
  if (!response.ok) {
    const detail = detailText((data as { detail?: unknown } | null)?.detail);
    throw new ApiFailure(`Error ${response.status}: ${detail ?? "the backend gave no reason. Check its log, then retry."}`, response.status);
  }
  return data as T;
}

export const postInit = (body: unknown): RequestInit => body instanceof FormData ? { method: "POST", body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
