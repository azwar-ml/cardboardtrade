import "server-only";
import { redirect } from "next/navigation";
import { loadJson, type Loaded } from "./load";
import { portal } from "./supplier-portal";
import { supplierOnboarding } from "./supplier-onboarding";

/** Admin read from the supplier portal API. Keeps the real status and message when it fails. */
export const portalGet = <T,>(path: string): Promise<Loaded<T>> => loadJson<T>(portal(path, undefined, "admin"));
/** Admin read from the supplier applications API. */
export const applicationsGet = <T,>(path: string): Promise<Loaded<T>> => loadJson<T>(supplierOnboarding(path));

export type Outcome = { ok: true; data: Record<string, unknown> } | { ok: false; detail: string };

/** Run an admin write and turn any failure into a short message the page can show (never a silent redirect). */
export async function attempt(request: Promise<Response>): Promise<Outcome> {
  let response: Response;
  try {
    response = await request;
  } catch {
    return { ok: false, detail: "The backend could not be reached. Nothing was saved." };
  }
  let body: unknown = null;
  try { body = await response.json(); } catch { /* no body */ }
  if (response.ok) return { ok: true, data: (body ?? {}) as Record<string, unknown> };
  const raw = (body as { detail?: unknown } | null)?.detail;
  let detail = typeof raw === "string" ? raw
    : raw && typeof raw === "object" && typeof (raw as { message?: unknown }).message === "string" ? String((raw as { message: string }).message)
    : Array.isArray(raw) ? "Check the entered values and try again." : `The backend answered with status ${response.status}.`;
  if (response.status === 401) detail = "Your session has ended. Sign in again.";
  if (response.status === 403) detail = "Your role does not allow this action.";
  return { ok: false, detail: detail.slice(0, 300) };
}

/** Redirect back to a page with a success or error message in the URL. */
export function finish(path: string, outcome: Outcome, okMessage: string, extra: Record<string, string> = {}): never {
  const query = new URLSearchParams(extra);
  if (outcome.ok) query.set("ok", okMessage); else query.set("err", outcome.detail);
  redirect(`${path}${path.includes("?") ? "&" : "?"}${query}`);
}

export const cleanMessage = (value: unknown) => (typeof value === "string" ? value.slice(0, 300) : "");
export const toInt = (value: unknown, min = 1, max = 100000) => Math.min(max, Math.max(min, Number.parseInt(String(value ?? ""), 10) || min));
