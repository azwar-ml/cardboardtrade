import "server-only";
import { db } from "./db";
import { hashPassword } from "./password";

/** Provision only the first explicitly configured console administrator. */
export function ensureConsoleAdmin() {
  const store = db();
  if (store.prepare("SELECT 1 FROM users LIMIT 1").get()) return;
  const password = process.env.CONSOLE_ADMIN_PASSWORD;
  if (!password) return;
  const email = process.env.CONSOLE_ADMIN_EMAIL?.trim().toLowerCase() || "admin@cardboardpackage.com";
  store.transaction(() => {
    if (store.prepare("SELECT 1 FROM users LIMIT 1").get()) return;
    store.prepare("INSERT INTO users(name,email,initials,role,password_hash) VALUES(?,?,'AD','admin',?)")
      .run("Super Admin", email, hashPassword(password));
  }).immediate();
}
