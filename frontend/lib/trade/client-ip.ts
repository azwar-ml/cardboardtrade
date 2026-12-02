import "server-only";
import { headers } from "next/headers";

/** How many proxies in front of Next add their own hop to x-forwarded-for. 0 (the default) means "trust nothing". */
export function trustedProxyHops(env: string | undefined = process.env.TRUSTED_PROXY_HOPS): number {
  const n = Number(env);
  return Number.isInteger(n) && n > 0 ? n : 0;
}

/** Pure part, easy to test: the client address that many hops from the right of x-forwarded-for, or null. */
export function pickClientIp(forwardedFor: string | null | undefined, hops: number): string | null {
  if (hops <= 0 || !forwardedFor) return null;
  const parts = forwardedFor.split(",").map((p) => p.trim()).filter(Boolean);
  const ip = parts[parts.length - hops];
  return ip ? ip.slice(0, 64) : null;
}

/**
 * Real client address, or null when we cannot trust one. x-forwarded-for is written by the caller, so it is
 * only used when TRUSTED_PROXY_HOPS says how many of our own proxies appended to it.
 */
export async function trustedClientIp(): Promise<string | null> {
  const hops = trustedProxyHops();
  if (!hops) return null;
  return pickClientIp((await headers()).get("x-forwarded-for"), hops);
}
