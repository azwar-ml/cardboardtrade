import "server-only";

/**
 * Result of a backend call made from a server component.
 * Pages must not turn every failure into "temporarily unavailable": keep the real status and message
 * so the page can show the right error state (and never pretend an error is an empty list).
 */
export type Loaded<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; detail: string; kind: "unreachable" | "signin" | "forbidden" | "setup" | "notfound" | "error" };

export async function loadJson<T>(request: Promise<Response>): Promise<Loaded<T>> {
  let response: Response;
  try {
    response = await request;
  } catch {
    return { ok: false, status: 0, kind: "unreachable", detail: "The backend service could not be reached." };
  }
  if (response.ok) {
    try {
      return { ok: true, data: (await response.json()) as T };
    } catch {
      return { ok: false, status: response.status, kind: "error", detail: "The backend returned a response that could not be read." };
    }
  }
  let detail = `The backend answered with status ${response.status}.`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string" && body.detail.trim()) detail = body.detail.trim().slice(0, 400);
  } catch { /* keep the generic text */ }
  const kind = response.status === 401 ? "signin" : response.status === 403 ? "forbidden" : response.status === 404 ? "notfound"
    : response.status === 503 && /migration|setup|configur|not installed|required/i.test(detail) ? "setup" : "error";
  return { ok: false, status: response.status, kind, detail };
}
