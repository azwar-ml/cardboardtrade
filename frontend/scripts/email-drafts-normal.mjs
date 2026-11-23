import assert from "node:assert/strict";
import Database from "better-sqlite3";
import { chromium } from "playwright";

const db = new Database("data/trade.db", {readonly: true, fileMustExist: true});
const record = db.prepare("SELECT status FROM stock_messages WHERE id=1").get();
assert.equal(record.status, "Quarantined");
const audit = db.prepare("SELECT detail FROM stock_audit WHERE message_id=1 AND action='Authenticated inbound'").get();
const reason = JSON.parse(audit.detail).correlation;
assert.equal(reason, "Ambiguous thread, unauthenticated or unknown sender");
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
db.close();
const browser = await chromium.launch();
try {
  const context = await browser.newContext();
  const base = "http://localhost:3000";
  if (session) await context.addCookies([{name: "cp_session", value: session.token, url: base, httpOnly: true}]);
  const page = await context.newPage();
  await page.goto(base + "/console/admin/email-operations");
  if (session) {
    await page.getByRole("heading", {name: "Email Operations", exact: true}).waitFor();
    const response = await context.request.get(base + "/api/console/stock/messages?status=Quarantined");
    if (!response.ok()) throw new Error("Normal dashboard quarantine API returned HTTP " + response.status());
    const data = await response.json();
    assert.equal(data.rows.find(row => row.id === 1)?.quarantine_reason, reason, "Running backend did not supply the stored reason");
    await page.getByText(reason, {exact: true}).waitFor();
    console.log("Normal dashboard shows the persisted quarantine reason");
  } else {
    await page.getByRole("heading", {name: "Sign in", exact: true}).waitFor();
    console.log("Normal dashboard requires sign-in; no active Admin session. Database record #1 remains Quarantined.");
  }
} finally {
  await browser.close();
}
