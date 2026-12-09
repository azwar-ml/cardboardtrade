import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import Database from "better-sqlite3";

const source = process.env.ENQUIRY_QA_SOURCE_DB;
const port = Number(process.env.ENQUIRY_QA_PORT ?? 3589);
const endpoint = "http://127.0.0.1:" + port + "/api/request";
const MAX_BODY = 81 * 1024 * 1024;

function enquiry(fields = {}) {
  const form = new FormData();
  for (const [name, value] of Object.entries({
    firstName: "Enquiry", lastName: "Fixture", email: "enquiry-fixture@example.test",
    company: "Enquiry test company", country: "US", message: "Carton specification", ...fields,
  })) {
    form.set(name, value);
  }
  return form;
}

function withAttachment(form = enquiry()) {
  form.append("files", new Blob(["Product,Quantity\nCarton,10\n"]), "cartons.csv");
  return form;
}

function post(body, forwarded = "192.0.2.10") {
  return fetch(endpoint, { method: "POST", body, headers: { "X-Forwarded-For": forwarded } });
}

async function listen(data, proxyHops) {
  // Confirm this test owns the port before creating a process.
  const probe = net.createServer();
  await new Promise((resolve, reject) => probe.listen(port, "127.0.0.1", resolve).once("error", reject));
  await new Promise((resolve, reject) => probe.close(error => error ? reject(error) : resolve()));
  const child = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "--port", String(port)], {
    env: { ...process.env, TRADE_DATA_DIR: data, TRUSTED_PROXY_HOPS: String(proxyHops),
      CARDBOARD_DISABLE_PROVIDERS: "1", STOCK_EMAIL_MODE: "mock", NEXT_TELEMETRY_DISABLED: "1" },
    stdio: ["ignore", "inherit", "inherit"],
  });
  async function stop() {
    if (child.exitCode !== null || child.signalCode !== null) return;
    const exited = once(child, "exit");
    child.kill();
    await exited;
  }
  try {
    for (let attempt = 0; attempt < 80; attempt++) {
      assert.equal(child.exitCode, null, "Next exited before becoming ready");
      const reply = await fetch(endpoint, { method: "OPTIONS" }).catch(() => null);
      if (reply?.ok) return stop;
      await delay(125);
    }
    throw new Error("Next did not become ready");
  } catch (error) {
    await stop();
    throw error;
  }
}

test("public enquiry limits and failed attachment cleanup on an isolated database", {
  skip: !source && "Set ENQUIRY_QA_SOURCE_DB and build the frontend to run this integration test.",
  timeout: 90_000,
}, async (context) => {
  const data = await fs.mkdtemp(path.join(os.tmpdir(), "cardboard-enquiry-"));
  context.after(() => fs.rm(data, { recursive: true, force: true }));
  const dbPath = path.join(data, "trade.db");
  const original = new Database(source, { readonly: true, fileMustExist: true });
  try {
    await original.backup(dbPath);
  } finally {
    original.close();
  }
  const copy = new Database(dbPath);
  const enquiryDir = path.join(data, "files", "enquiries");
  const files = () => fs.readdir(enquiryDir, { recursive: true }).catch(error => {
    if (error.code === "ENOENT") return [];
    throw error;
  });
  const count = () => copy.prepare("SELECT count(*) AS n FROM enquiries").get().n;
  const baseline = count();
  let stop = await listen(data, 1);
  try {
    const mixed = withAttachment();
    mixed.append("files", new Blob(["bad signature"]), "invalid.pdf");
    assert.equal((await post(mixed)).status, 400);
    assert.deepEqual(await files(), []);
    assert.equal(count(), baseline);

    assert.equal((await post(withAttachment(enquiry({ subject: "Selling request", country: "Pakistan" })))).status, 400);
    assert.equal((await post(withAttachment(enquiry({ subject: "General inquiry" })))).status, 400);
    assert.equal((await post(enquiry({ length: "410", width: "200" }))).status, 400);
    copy.exec(`CREATE TRIGGER reject_enquiry_fixture BEFORE INSERT ON enquiries
      BEGIN SELECT RAISE(ABORT, 'QA source insert failure'); END`);
    assert.equal((await post(withAttachment())).status, 500);
    copy.exec("DROP TRIGGER reject_enquiry_fixture");
    assert.deepEqual(await files(), []);
    assert.equal(count(), baseline);
    assert.equal(copy.prepare("SELECT count(*) AS n FROM discovery_leads WHERE email=?").get("enquiry-fixture@example.test").n, 0);

    const saved = await post(withAttachment(enquiry({ length: "410", width: "200", height: "175" })));
    assert.equal(saved.status, 200);
    const { id } = await saved.json();
    const row = copy.prepare("SELECT attachments,message FROM enquiries WHERE id=?").get(id);
    assert.equal(row.message, "Box design (L × W × H): 410 × 200 × 175 mm\n\nCarton specification");
    const [attachment] = JSON.parse(row.attachments);
    assert.match(attachment, /-cartons\.csv$/);
    assert.equal(await fs.readFile(path.join(data, "files", attachment), "utf8"), "Product,Quantity\nCarton,10\n");
    assert.equal(copy.prepare("SELECT count(*) AS n FROM discovery_sources WHERE enquiry_id=?").get(id).n, 0);

    const body = new ReadableStream({
      start(controller) {
        const chunk = new Uint8Array(1024 * 1024);
        for (let bytes = 0; bytes <= MAX_BODY; bytes += chunk.byteLength) controller.enqueue(chunk);
        controller.close();
      },
    });
    const oversized = await fetch(endpoint, { method: "POST", body, duplex: "half",
      headers: { "Content-Type": "multipart/form-data; boundary=qa", "X-Forwarded-For": "192.0.2.11" } });
    assert.equal(oversized.status, 413);
    assert.equal(count(), baseline + 1);

    const malformed = () => new FormData();
    const outcomes = await Promise.all(Array.from({ length: 7 }, (_, index) =>
      post(malformed(), "198.51.100." + (index + 1) + ", 192.0.2.20")));
    assert.deepEqual(outcomes.map(reply => reply.status).sort(), [400, 400, 400, 400, 400, 400, 429]);
    const denied = outcomes.find(reply => reply.status === 429);
    assert(Number(denied.headers.get("retry-after")) > 0);
    assert.doesNotMatch(JSON.stringify(copy.prepare("SELECT visitor FROM enquiry_request_limits").all()), /192\.0\.2/);

    await stop();
    stop = await listen(data, 0);
    for (const index of [1, 2]) {
      assert.equal((await post(malformed(), "192.0.2." + index)).status, 400);
    }
    assert.equal(copy.prepare("SELECT count(*) AS n FROM enquiry_request_limits WHERE visitor<>'shared'").get().n, 3);
    copy.prepare("UPDATE enquiry_request_limits SET attempts=59 WHERE visitor='shared'").run();
    assert.equal((await post(malformed(), "192.0.2.1")).status, 400);
    assert.equal((await post(malformed(), "192.0.2.2")).status, 429);
    assert.equal(count(), baseline + 1);
    assert.deepEqual(copy.pragma("integrity_check"), [{ integrity_check: "ok" }]);
    assert.deepEqual(copy.pragma("foreign_key_check"), []);
  } finally {
    await stop();
    copy.close();
  }
});
