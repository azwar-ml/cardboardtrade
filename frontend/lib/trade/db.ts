import "server-only";
import Database from "better-sqlite3";
import fs from "node:fs";
import path from "node:path";

// Resolve relative overrides against the frontend application in both runtimes.
const FRONTEND_DIR = fs.existsSync(path.join(process.cwd(), "frontend/package.json")) ? path.join(process.cwd(), "frontend") : process.cwd();
export const DATA_DIR = path.resolve(FRONTEND_DIR, process.env.TRADE_DATA_DIR || "data");
export const FILES_DIR = path.join(DATA_DIR, "files");
export const OUTBOX_DIR = path.join(DATA_DIR, "outbox");
for (const d of [DATA_DIR, FILES_DIR, OUTBOX_DIR]) fs.mkdirSync(d, { recursive: true });

const g = globalThis as unknown as { __tradeDb?: Database.Database };

export function db() {
  if (g.__tradeDb) return g.__tradeDb;
  const d = new Database(path.join(DATA_DIR, "trade.db"));
  d.pragma("journal_mode = WAL");
  d.pragma("foreign_keys = ON");
  const needsDiscovery = !d.prepare("SELECT 1 FROM sqlite_master WHERE name='discovery_leads'").get();
  if (needsDiscovery) {
    const backup = path.join(DATA_DIR, `trade.db.pre-discovery-${Date.now()}.bak`);
    d.exec(`VACUUM INTO '${backup.replaceAll("'", "''")}'`);
  }
  d.exec(fs.readFileSync(path.resolve(FRONTEND_DIR, "../backend/core/console.sql"), "utf8"));
  // Add-only change: login_attempts.updated_at lets old attempts be purged. Existing rows are kept.
  if (!(d.prepare("PRAGMA table_info(login_attempts)").all() as { name: string }[]).some((c) => c.name === "updated_at")) d.exec("ALTER TABLE login_attempts ADD COLUMN updated_at TEXT");
  if (needsDiscovery) {
    const schema = fs.readFileSync(path.resolve(FRONTEND_DIR, "../backend/agents/supplier_discovery/schema.sql"), "utf8");
    d.transaction(() => d.exec(schema))();
  }
  g.__tradeDb = d;
  return d;
}


export const json = <T,>(s: string | null | undefined, fallback: T): T => { try { return s ? (JSON.parse(s) as T) : fallback; } catch { return fallback; } };

export function getSetting(key: string, fallback: string) {
  const r = db().prepare("SELECT value FROM settings WHERE key = ?").get(key) as { value: string } | undefined;
  return r?.value ?? fallback;
}
export function setSetting(key: string, value: string) {
  db().prepare("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value").run(key, value);
}
