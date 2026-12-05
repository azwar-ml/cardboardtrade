import "server-only";
import { createHash } from "node:crypto";
import { isIP, SocketAddress } from "node:net";
import type Database from "better-sqlite3";
import { trustedClientIp } from "./client-ip";

export const MAX_ENQUIRY_FILES = 8;
export const MAX_ENQUIRY_FILE_BYTES = 10 * 1024 * 1024;
const MAX_REQUEST_BYTES = MAX_ENQUIRY_FILES * MAX_ENQUIRY_FILE_BYTES + 1024 * 1024;
const WINDOW_SECONDS = 15 * 60;
const PER_VISITOR_LIMIT = 6;
const SHARED_LIMIT = 60;

export async function enquiryRetryAfter(database: Database.Database) {
  const ip = await trustedClientIp();
  const family = ip ? isIP(ip) : 0;
  const address = ip && family
    ? new SocketAddress({ address: ip, family: family === 6 ? "ipv6" : "ipv4" }).address
    : null;
  const visitor = address ? createHash("sha256").update(address).digest("hex") : null;
  const seconds = Math.floor(Date.now() / 1000);
  const bucket = Math.floor(seconds / WINDOW_SECONDS);
  const read = database.prepare("SELECT attempts FROM enquiry_request_limits WHERE bucket=? AND visitor=?");
  const write = database.prepare(`INSERT INTO enquiry_request_limits (bucket, visitor, attempts) VALUES (?, ?, 1)
    ON CONFLICT (bucket, visitor) DO UPDATE SET attempts = attempts + 1`);
  const attempts = (key: string) => (read.get(bucket, key) as { attempts: number } | undefined)?.attempts ?? 0;
  const allowed = database.transaction(() => {
    database.prepare("DELETE FROM enquiry_request_limits WHERE bucket < ?").run(bucket);
    if (attempts("shared") >= SHARED_LIMIT || (visitor && attempts(visitor) >= PER_VISITOR_LIMIT)) return false;
    write.run(bucket, "shared");
    if (visitor) write.run(bucket, visitor);
    return true;
  }).immediate();
  return allowed ? null : WINDOW_SECONDS - seconds % WINDOW_SECONDS;
}

export async function readEnquiryForm(request: Request) {
  if (Number(request.headers.get("content-length")) > MAX_REQUEST_BYTES) {
    return { error: "Request exceeds 81 MB.", status: 413 } as const;
  }

  let size = 0;
  let tooLarge = false;
  const content = request.body?.pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
    transform(chunk, controller) {
      size += chunk.byteLength;
      if (size > MAX_REQUEST_BYTES) {
        tooLarge = true;
        controller.error(new Error("Enquiry body too large"));
        return;
      }
      controller.enqueue(chunk);
    },
  }));
  try {
    const headers = { "Content-Type": request.headers.get("content-type") ?? "" };
    return { form: await new Response(content, { headers }).formData() };
  } catch {
    return tooLarge
      ? { error: "Request exceeds 81 MB.", status: 413 } as const
      : { error: "Invalid request.", status: 400 } as const;
  }
}
