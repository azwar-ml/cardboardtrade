import "server-only";
import { createHash } from "node:crypto";
import path from "node:path";
import { currentUser, type User } from "./auth";
import { DATA_DIR } from "./db";

/**
 * Shared proxy for the console API routes under app/api/console/*.
 * It checks the signed-in user, validates the path, forwards only a short list of headers,
 * and turns a backend failure into a JSON error. Keep route files thin and put the logic here.
 */

/** Per-service env var names that already existed before BACKEND_URL_<SERVICE>. They still work. */
const LEGACY_ENV: Record<string, string> = {
  STOCK: "AGENTS_API_URL", CATALOG: "AGENTS_API_URL", DISCOVERY: "AGENTS_API_URL", QUALIFICATION: "AGENTS_API_URL",
  BUYER_DISCOVERY: "BUYER_DISCOVERY_BACKEND_URL", EXPORT_QUOTES: "BUYER_DISCOVERY_BACKEND_URL",
  BUYER_INTENT: "BUYER_INTENT_BACKEND_URL", BUYER_MATCHING: "BUYER_MATCH_BACKEND_URL", OPERATIONS: "OPERATIONS_BACKEND_URL",
};

/** Base URL: BACKEND_URL_<SERVICE>, then the old per-service name, then BACKEND_URL, then local. No trailing slash. */
export function backendBase(service: string, extraEnv: string[] = []): string {
  const key = service.toUpperCase().replace(/-/g, "_");
  const legacy = LEGACY_ENV[key];
  const value = process.env[`BACKEND_URL_${key}`] || (legacy ? process.env[legacy] : undefined) || extraEnv.map((n) => process.env[n]).find(Boolean) || process.env.BACKEND_URL || "http://127.0.0.1:8000";
  return value.replace(/\/+$/, "");
}

/**
 * The value the backend sends in X-Trade-Database. If TRADE_DEPLOYMENT_ID is set it is the sha256 hex of that
 * exact string (utf-8). Otherwise it is the sha256 hex of the local database path, as before.
 */
export function expectedDatabaseIdentity(): string {
  const deployment = process.env.TRADE_DEPLOYMENT_ID;
  if (deployment) return createHash("sha256").update(deployment, "utf8").digest("hex");
  return createHash("sha256").update(path.join(DATA_DIR, "trade.db").replaceAll("\\", "/").toLowerCase()).digest("hex");
}

const FORWARD_HEADERS = ["cookie", "accept", "x-forwarded-for"];
const STRICT_SEGMENT = /^[a-z0-9-]+$/;
const LAX_SEGMENT = /^[A-Za-z0-9_.-]+$/;
export const MAX_BODY_BYTES = 22 * 1024 * 1024;

export type ProxyConfig = {
  /** Service name, for example "stock" or "buyer-matching". Used for the env var and the log text. */
  service: string;
  /** Backend route prefix after /api/v1/, for example "stock" or "buyer-rfq". */
  prefix: string;
  /** "user" = any signed-in user. "admin" = admin only. The backend checks the session cookie again. */
  auth: "user" | "admin";
  /** Allowed characters for each path segment. Default is lowercase letters, digits and "-". "." and ".." are always refused. */
  segment?: RegExp;
  /** Also forward the Origin header (the operations backend checks it). */
  forwardOrigin?: boolean;
  timeoutMs?: number;
  /** Check X-Trade-Database. "strict" also fails when the header is missing. */
  identity?: "strict" | "lenient";
  identityMessage?: { detail: string; code?: string };
  /** Message and status when the backend cannot be reached. Default is a 502. */
  unavailable?: { detail: string; code?: string; status?: number };
  /** Optional last look at the backend answer. Return a Response to replace it. */
  inspect?: (ctx: { response: Response; identity: string | null; path: string[]; base: string }) => Response | null;
};

const json = (body: Record<string, unknown>, status: number) => Response.json(body, { status, headers: { "Cache-Control": "no-store" } });

/** Page-free sign-in check for route handlers (requireUser redirects, which is wrong for an API). */
export async function apiUser(role: "user" | "admin"): Promise<{ error: Response } | { error?: undefined; user: User }> {
  const user = await currentUser();
  if (!user) return { error: json({ detail: "Sign in required" }, 401) };
  if (role === "admin" && user.role !== "admin") return { error: json({ detail: "Admin access required" }, 403) };
  return { user };
}

export function validPath(parts: string[], segment: RegExp): boolean {
  return parts.length > 0 && parts.every((p) => p !== "." && p !== ".." && segment.test(p));
}

export async function proxyToBackend(req: Request, params: Promise<{ path: string[] }>, cfg: ProxyConfig): Promise<Response> {
  const gate = await apiUser(cfg.auth);
  if (gate.error) return gate.error;

  const origin = req.headers.get("origin");
  if (req.method !== "GET" && req.method !== "HEAD") {
    if (!origin) return json({ detail: "Origin required for console changes" }, 403);
    try {
      const source = new URL(origin);
      if (source.host !== req.headers.get("host") || !["http:", "https:"].includes(source.protocol)) return json({ detail: "Untrusted origin" }, 403);
    } catch { return json({ detail: "Invalid origin" }, 403); }
  }

  const { path: parts } = await params;
  if (!validPath(parts, cfg.segment ?? STRICT_SEGMENT)) return json({ detail: "Invalid path" }, 400);

  const base = backendBase(cfg.service);
  const unavailable = cfg.unavailable ?? { detail: `The ${cfg.service} backend is unavailable. Check that the service is running and retry.`, status: 502 };
  try {
    const headers = new Headers();
    for (const name of FORWARD_HEADERS) { const v = req.headers.get(name); if (v) headers.set(name, v); }
    if (cfg.forwardOrigin && origin) headers.set("origin", origin);
    const hasBody = req.method !== "GET" && req.method !== "HEAD";
    headers.set("content-type", (hasBody && req.headers.get("content-type")) || "application/json");

    let body: ArrayBuffer | undefined;
    if (hasBody) {
      if (Number(req.headers.get("content-length") ?? 0) > MAX_BODY_BYTES) return json({ detail: "File too large" }, 413);
      body = await req.arrayBuffer();
      if (body.byteLength > MAX_BODY_BYTES) return json({ detail: "File too large" }, 413);
    }
    const search = new URL(req.url).search;
    const response = await fetch(`${base}/api/v1/${cfg.prefix}/${parts.map(encodeURIComponent).join("/")}${search}`, {
      method: req.method, headers, body, cache: "no-store", signal: AbortSignal.timeout(cfg.timeoutMs ?? 30000),
    });

    const identity = response.headers.get("X-Trade-Database");
    if (cfg.identity && (cfg.identity === "strict" ? identity !== expectedDatabaseIdentity() : identity && identity !== expectedDatabaseIdentity())) {
      const m = cfg.identityMessage ?? { detail: "The backend is outdated or uses a different database. Start both services with the same TRADE_DATA_DIR or TRADE_DEPLOYMENT_ID." };
      return json(m, 503);
    }
    const custom = cfg.inspect?.({ response, identity, path: parts, base });
    if (custom) return custom;

    const out: Record<string, string> = {
      "Content-Type": response.headers.get("content-type") ?? "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    };
    const disposition = response.headers.get("content-disposition");
    if (disposition) out["Content-Disposition"] = disposition;
    return new Response(await response.arrayBuffer(), { status: response.status, headers: out });
  } catch {
    return json({ detail: unavailable.detail, ...(unavailable.code ? { code: unavailable.code } : {}) }, unavailable.status ?? 502);
  }
}

export { LAX_SEGMENT, STRICT_SEGMENT };
