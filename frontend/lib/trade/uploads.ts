import "server-only";
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";
import { db, FILES_DIR } from "./db";
import { checkRows, readTabular, type Issue, type Row } from "./template";

export type StoredFile = { name: string; path: string; sha256: string; size: number; type: string };

export function storeFile(buf: Buffer, name: string, type = "application/octet-stream"): StoredFile {
  const sha256 = createHash("sha256").update(buf).digest("hex");
  const safe = path.basename(name).replace(/[^\w.\- ]+/g, "_").slice(-120);
  const rel = path.join(new Date().toISOString().slice(0, 7), `${sha256.slice(0, 12)}-${safe}`);
  const abs = path.join(FILES_DIR, rel);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  if (!fs.existsSync(abs)) fs.writeFileSync(abs, buf);
  return { name: safe, path: rel, sha256, size: buf.length, type };
}
export const fileAbs = (rel: string) => path.join(FILES_DIR, rel);

/** Create an upload, store its files and run the contract check straight away (Uploaded → Checked / Failed). */
export async function createUpload(input: { vendorId: number; raw: StoredFile[]; transformed: StoredFile; userId: number | null; note?: string }) {
  const r = db().prepare("INSERT INTO uploads(vendor_id, raw_files, transformed_file, transformed_sha, created_by, note) VALUES (?,?,?,?,?,?)")
    .run(input.vendorId, JSON.stringify(input.raw), input.transformed.path, input.transformed.sha256, input.userId, input.note ?? null);
  const id = Number(r.lastInsertRowid);
  await runCheck(id);
  return id;
}

export async function runCheck(uploadId: number) {
  const u = db().prepare("SELECT transformed_file,status FROM uploads WHERE id = ?").get(uploadId) as { transformed_file: string; status: string } | undefined;
  if (!u) throw new Error("Upload not found");
  if (u.status === "published" || u.status === "superseded") return;
  let issues: Issue[] = [], rows: Row[] = [], okIdx: number[] = [], total = 0;
  try {
    const buf = fs.readFileSync(fileAbs(u.transformed_file));
    const t = await readTabular(buf, u.transformed_file);
    if (!t.headers.length) issues = [{ row: 0, column: "—", level: "error", message: "No header row with “Supplier SKU” found. Use the Cardboard Package template." }];
    else if (!t.rows.length) issues = [{ row: 0, column: "—", level: "error", message: "The file has no stock rows (the template's EXAMPLE row is ignored)." }];
    else { const c = checkRows(t.headers, t.rows); issues = c.issues; rows = c.rows; okIdx = c.okIdx; total = t.rows.length; }
  } catch (e) {
    issues = [{ row: 0, column: "—", level: "error", message: `Could not read the file: ${(e as Error).message}` }];
  }
  const ok = rows.length ? okIdx.length : 0;
  const status = ok > 0 ? "checked" : "failed";
  db().prepare("UPDATE uploads SET status = ?, rows_total = ?, rows_ok = ?, rows_error = ?, issues = ?, parsed = ?, checked_at = datetime('now') WHERE id = ? AND status IN ('uploaded','checked','failed')")
    .run(status, total, ok, total - ok, JSON.stringify(issues), JSON.stringify(rows.map((r, i) => ({ ...r, _ok: okIdx.includes(i) }))), uploadId);
}
