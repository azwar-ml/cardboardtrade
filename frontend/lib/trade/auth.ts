import "server-only";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { createHash, randomBytes } from "node:crypto";
import { trustedClientIp } from "./client-ip";
import { permits, type Capability, type ConsoleRole } from "./roles";
import { db } from "./db";
import { ensureConsoleAdmin } from "./seed";
import { hashPassword, verifyPassword } from "./password";
export { hashPassword };

export type User = { id: number; name: string; email: string; initials: string; role: ConsoleRole };
const COOKIE = "cp_session";

/** Only the stored value is hashed: the cookie keeps the raw token, so a copy of the database cannot sign in. */
const sessionHash = (token: string) => createHash("sha256").update(token).digest("hex");
// Checked when the email does not exist, so a missing user takes as long as a wrong password.
const DUMMY_HASH = hashPassword("dummy-password-for-timing");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function login(email: string, password: string) {
  ensureConsoleAdmin();
  const d = db(), normalized = email.trim().toLowerCase();
  // The attempt counter is per email AND client address, so a stranger cannot lock the real user out from another address.
  // Without TRUSTED_PROXY_HOPS the address is unknown (headers can be forged), so the key is per email only.
  const address = await trustedClientIp();
  const key = `${normalized}|${address ?? "unknown"}`;
  // The hard 15-minute lock is used only when the address is trusted. Without it the key is per email, and anyone
  // could lock the real admin out forever; the per-email slow-down below then does the job alone (review 2026-12-01).
  const canLock = address !== null && address !== undefined;
  // Per-email slow-down (never a hard lock): after 5 tries in 15 minutes each answer waits 1s, 2s, 4s, up to 8s.
  const slowKey = `slow|${normalized}`;
  d.prepare("DELETE FROM login_attempts WHERE updated_at IS NULL OR updated_at < ?").run(new Date(Date.now() - 24 * 3600_000).toISOString());
  const limit = d.prepare("SELECT failures,locked_until FROM login_attempts WHERE email=?").get(key) as { failures: number; locked_until: string | null } | undefined;
  if (limit?.locked_until && limit.locked_until > new Date().toISOString()) return false;
  const slow = d.prepare("SELECT failures,updated_at FROM login_attempts WHERE email=?").get(slowKey) as { failures: number; updated_at: string | null } | undefined;
  const recent = slow?.updated_at && slow.updated_at > new Date(Date.now() - 15 * 60_000).toISOString() ? slow.failures : 0;
  // Count the try now (before waiting), so parallel tries see a growing number.
  d.prepare("INSERT INTO login_attempts(email,failures,locked_until,updated_at) VALUES(?,?,NULL,?) ON CONFLICT(email) DO UPDATE SET failures=excluded.failures,updated_at=excluded.updated_at").run(slowKey, recent + 1, new Date().toISOString());
  if (recent >= 5) await sleep(Math.min(2 ** (recent - 5), 8) * 1000);
  const u = d.prepare("SELECT * FROM users WHERE lower(email) = ? AND active = 1").get(normalized) as (User & { password_hash: string }) | undefined;
  const passwordOk = verifyPassword(password, u?.password_hash ?? DUMMY_HASH);
  if (!u || !passwordOk) {
    const failures = limit?.locked_until ? 0 : limit?.failures ?? 0;
    const next = failures + 1;
    const locked = canLock && next >= 5 ? new Date(Date.now() + 15 * 60_000).toISOString() : null;
    d.prepare("INSERT INTO login_attempts(email,failures,locked_until,updated_at) VALUES(?,?,?,?) ON CONFLICT(email) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until,updated_at=excluded.updated_at").run(key, next, locked, new Date().toISOString());
    return false;
  }
  d.prepare("DELETE FROM login_attempts WHERE email IN (?,?)").run(key, slowKey);
  const token = randomBytes(24).toString("hex");
  const expires = new Date(Date.now() + 1000 * 60 * 60 * 12).toISOString();
  db().prepare("INSERT INTO sessions(token, user_id, expires_at) VALUES (?,?,?)").run(sessionHash(token), u.id, expires);
  (await cookies()).set(COOKIE, token, { httpOnly: true, sameSite: "lax", path: "/", expires: new Date(expires), secure: process.env.NODE_ENV === "production" });
  return true;
}

export async function logout() {
  const c = await cookies();
  const t = c.get(COOKIE)?.value;
  if (t) db().prepare("DELETE FROM sessions WHERE token = ?").run(sessionHash(t));
  c.delete(COOKIE);
}

export async function currentUser(): Promise<User | null> {
  const t = (await cookies()).get(COOKIE)?.value;
  if (!t) return null;
  const u = db().prepare(`SELECT u.id, u.name, u.email, u.initials, u.role FROM sessions s JOIN users u ON u.id = s.user_id
    WHERE s.token = ? AND s.expires_at > ? AND u.active = 1`).get(sessionHash(t), new Date().toISOString()) as User | undefined;
  return u ?? null;
}

/** Use at the top of every console page / action. */
export async function requireUser(capability?: Capability) {
  const u = await currentUser();
  if (!u) redirect("/console/login");
  if (capability && !permits(u.role, capability)) redirect("/console?denied=1");
  return u;
}
