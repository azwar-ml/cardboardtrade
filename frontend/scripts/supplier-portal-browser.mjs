import assert from "node:assert/strict";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import Database from "better-sqlite3";
import { chromium } from "playwright";

const frontend = fileURLToPath(new URL("..", import.meta.url));
const backend = path.resolve(frontend, "../backend");
const python = path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const data = fs.mkdtempSync(path.join(os.tmpdir(), "cardboard-supplier-browser-"));
const web = "http://127.0.0.1:3431";
const api = "http://127.0.0.1:8431";
const env = {
  ...process.env, TRADE_DATA_DIR: data, AGENTS_API_URL: api, STOCK_QA_DIST_DIR: ".next-stock-qa",
  SUPPLIER_EMAIL_MODE: "test", SUPPLIER_PUBLIC_URL: web, CARDBOARD_RECOVERY_MODE: "1",
  RESEND_API_KEY: "", SERPAPI_API_KEY: "", STOCK_EMAIL_MODE: "mock", PYTHONDONTWRITEBYTECODE: "1",
};

const children = [];
function start(command, args, cwd) {
  const child = spawn(command, args, { cwd, env, stdio: "inherit", windowsHide: true });
  child.on("error", (error) => console.error(error.message));
  children.push(child);
}
function run(command, args, cwd) {
  const result = spawnSync(command, args, { cwd, env, stdio: "inherit", windowsHide: true });
  if (result.error) throw result.error;
  assert.equal(result.status, 0);
}
async function wait(url) {
  const until = Date.now() + 45000;
  while (Date.now() < until) {
    try { if ((await fetch(url, { signal: AbortSignal.timeout(2000) })).ok) return; } catch {}
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

let browser;
try {
  run(process.execPath, ["scripts/prepare-disposable-qa.mjs", data], frontend);
  start(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3431"], frontend);
  await wait(web + "/console/login");
  run(python, ["-m", "agents.supplier_discovery.portal_migration", "--database", path.join(data, "trade.db")], backend);
  start(python, ["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8431"], backend);
  await wait(api + "/health");

  browser = await chromium.launch({ headless: true });
  const user = await browser.newContext();
  const form = await user.newPage();
  await form.goto(web + "/become-a-supplier");
  for (const [name, value] of Object.entries({
    company: "Browser Test Packaging", representative: "Browser Test", email: "supplier@qa.invalid",
    phone: "03001234567", address: "Industry Road", city: "Lahore", business_type: "Manufacturer",
    categories: "Shipping cartons",
  })) await form.locator(`[name="${name}"]`).fill(value);
  await form.getByRole("button", { name: "Submit application" }).click();
  await form.getByRole("status").getByText("Your supplier application has been received for review.").waitFor();

  const staff = await browser.newPage();
  await staff.goto(web + "/console/login");
  await staff.getByLabel("Email").fill("admin@qa.invalid");
  await staff.getByLabel("Password").fill("qa-admin-pass");
  await staff.getByRole("button", { name: "Sign in" }).click();
  await staff.waitForURL(web + "/console");
  await staff.goto(web + "/console/supplier-enquiries");
  await staff.getByRole("link", { name: "Browser Test Packaging" }).click();
  await staff.getByRole("button", { name: "Open supplier onboarding" }).click();
  await staff.waitForURL(/\/console\/vendors\/\d+\/management/);
  await staff.getByRole("button", { name: "Send invitation" }).click();
  await staff.getByText("Test accepted", { exact: false }).waitFor();
  const vendorId = Number(new URL(staff.url()).pathname.split("/")[3]);
  const token = randomBytes(32).toString("base64url");
  const db = new Database(path.join(data, "trade.db"));
  try {
    const change = db.prepare("UPDATE supplier_access_tokens SET digest=? WHERE vendor_id=? AND purpose='invite' AND status='Test accepted'")
      .run(createHash("sha256").update(token).digest("hex"), vendorId);
    assert.equal(change.changes, 1);
  } finally {
    db.close();
  }
  await form.goto(web + "/supplier/register?token=" + token);
  const password = "browser-" + randomUUID();
  await form.getByLabel("Password").fill(password);
  await form.getByRole("button", { name: "Continue" }).click();
  await form.waitForURL(/\/supplier\/login\?ready=1/);
  await form.getByLabel("Email").fill("supplier@qa.invalid");
  await form.getByLabel("Password").fill(password);
  await form.getByRole("button", { name: "Continue" }).click();
  await form.waitForURL(web + "/supplier/dashboard");
  await form.getByText("Profile incomplete", { exact: true }).waitFor();
  await form.getByRole("link", { name: "Company profile" }).click();
  await form.getByLabel("Registration, locations").fill("Registered manufacturer in Lahore");
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await staff.reload();
  await staff.getByText("Registered manufacturer in Lahore").waitFor();
  await form.getByRole("link", { name: "Business documents" }).click();
  await form.locator('input[type="file"]').setInputFiles({
    name: "registration.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%%EOF\n"),
  });
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await form.getByRole("link", { name: "Products", exact: true }).click();
  await form.getByLabel("Title").fill("Browser Test Carton");
  await form.getByLabel("Product SKU").fill("BROWSER-SKU-1");
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await form.getByRole("link", { name: "Stock and pricing" }).click();
  async function submitStock(quantity) {
    const today = new Date().toISOString().slice(0, 10);
    await form.locator('[name="parent_id"]').selectOption({ label: "Browser Test Carton" });
    for (const [name, value] of Object.entries({
      title: "Browser Test Lot", key: "BROWSER-LOT-1", quantity: String(quantity),
      moq: "10", length_mm: "100", width_mm: "200", height_mm: "300",
      price: "3.50", warehouse: "Lahore", evidence: "Warehouse count", valid_until: today, confirmed: today,
    })) await form.locator(`[name="${name}"]`).fill(value);
    await form.getByRole("button", { name: "Save submission" }).click();
    await form.getByRole("status").getByText("Submission saved.").waitFor();
  }
  await submitStock(200);
  await staff.reload();
  for (const title of ["registration.pdf", "Browser Test Packaging", "Browser Test Carton", "Browser Test Lot"]) {
    const card = staff.getByRole("heading", { name: title, level: 3 }).locator("..");
    await card.locator('[name="decision"]').selectOption("Approved");
    await card.getByLabel("Review reason").fill("Reviewed in the browser fixture");
    await card.getByRole("button", { name: "Save decision" }).click();
    await card.getByText(/· Approved/).waitFor();
  }
  await staff.goto(web + "/console/verified-inventory");
  await staff.getByText("Browser Test Carton", { exact: true }).waitFor();
  await submitStock(100);
  await staff.reload();
  await staff.getByText("No verified stock matches this search.").waitFor();
  await form.getByRole("button", { name: "Sign out" }).click();
  await form.waitForURL(web + "/supplier/login");
  console.log("Supplier browser workflow passed: application, invitation, registration, approval, verified stock, revision invalidation, and logout.");
} finally {
  await browser?.close();
  for (const child of children) child.kill();
}
