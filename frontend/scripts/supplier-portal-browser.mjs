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
const backend = process.env.SUPPLIER_QA_BACKEND || path.resolve(frontend, "../backend");
const python = process.env.SUPPLIER_QA_PYTHON || path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const data = fs.mkdtempSync(path.join(os.tmpdir(), "cardboard-supplier-browser-"));
const webPort = process.env.SUPPLIER_QA_WEB_PORT || "3431";
const apiPort = process.env.SUPPLIER_QA_API_PORT || "8431";
const web = `http://127.0.0.1:${webPort}`;
const api = `http://127.0.0.1:${apiPort}`;
const env = {
  ...process.env, TRADE_DATA_DIR: data, AGENTS_API_URL: api, STOCK_QA_DIST_DIR: process.env.STOCK_QA_DIST_DIR ?? ".next-stock-qa",
  SUPPLIER_EMAIL_MODE: "test", SUPPLIER_PUBLIC_URL: web, CARDBOARD_RECOVERY_MODE: "1",
  CARDBOARD_SERVICES: "supplier_portal,catalog,operations", CARDBOARD_WORKERS: "none",
  CARDBOARD_DISABLE_PROVIDERS: "1", RESEND_API_KEY: "", SERPAPI_API_KEY: "", STOCK_EMAIL_MODE: "mock", PYTHONDONTWRITEBYTECODE: "1",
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
  run(python, ["-m", "core.role_migration", "--database", path.join(data, "trade.db")], backend);
  start(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", webPort], frontend);
  await wait(web + "/console/login");
  run(python, ["-m", "agents.supplier_discovery.portal_migration", "--database", path.join(data, "trade.db")], backend);
  start(python, ["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", apiPort], backend);
  await wait(api + "/health");
  assert.equal((await fetch(api + "/api/v1/discovery/summary")).status, 404);

  browser = await chromium.launch({ headless: true });
  const evidencePage = await browser.newPage();
  await evidencePage.setContent("<h1>Synthetic supplier evidence</h1><p>For offline browser testing only.</p>");
  const evidencePdf = await evidencePage.pdf();
  await evidencePage.close();
  const user = await browser.newContext();
  const form = await user.newPage();
  form.setDefaultTimeout(12000);
  await form.goto(web + "/become-a-supplier");
  for (const [name, value] of Object.entries({
    company: "Browser Test Packaging", representative: "Browser Test", email: "supplier@qa.invalid",
    phone: "03001234567", address: "Industry Road", city: "Lahore", business_type: "Manufacturer",
    categories: "Shipping cartons",
  })) await form.locator(`[name="${name}"]`).fill(value);
  await form.getByRole("button", { name: "Submit application" }).click();
  await form.getByRole("status").getByText("Your supplier application has been received for review.").waitFor();

  const staff = await browser.newPage();
  staff.setDefaultTimeout(12000);
  await staff.goto(web + "/console/login");
  await staff.getByLabel("Email").fill("admin@qa.invalid");
  await staff.getByLabel("Password").fill("qa-admin-pass");
  await staff.getByRole("button", { name: "Sign in" }).click();
  await staff.waitForURL(web + "/console");
  await staff.goto(web + "/console/admin/users");
  async function addRole(name, email, role) {
    const addUser = staff.getByRole("button", { name: "Add user" }).locator("..");
    await addUser.getByPlaceholder("Full name").fill(name);
    await addUser.getByPlaceholder("Email", { exact: true }).fill(email);
    await addUser.locator('select[name="role"]').selectOption(role);
    await addUser.getByPlaceholder("Password (8+ chars)").fill("qa-role-pass");
    await addUser.getByRole("button", { name: "Add user" }).click();
    await staff.getByText(name, { exact: true }).waitFor();
  }
  await addRole("QA Supplier Manager", "manager@qa.invalid", "supplier_manager");
  await addRole("QA Finance", "finance@qa.invalid", "finance");

  async function consoleUser(email, password) {
    const page = await browser.newPage();
    page.setDefaultTimeout(12000);
    await page.goto(web + "/console/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL(web + "/console");
    return page;
  }
  const [manager, finance, sales] = await Promise.all([
    consoleUser("manager@qa.invalid", "qa-role-pass"),
    consoleUser("finance@qa.invalid", "qa-role-pass"),
    consoleUser("sales@qa.invalid", "qa-sales-pass"),
  ]);
  for (const page of [manager, sales]) {
    assert.equal((await page.request.get(web + "/api/console/inventory/export")).status(), 403);
  }
  assert.equal((await finance.request.get(web + "/api/console/inventory/export")).status(), 200);
  await manager.goto(web + "/console/verification");
  await manager.getByRole("heading", { name: "Verification Center" }).waitFor();
  await sales.goto(web + "/console/verification");
  await sales.waitForURL(/denied=1/);
  await finance.goto(web + "/console/admin/users");
  await finance.waitForURL(/denied=1/);

  await staff.goto(web + "/console/supplier-enquiries");
  await staff.getByRole("link", { name: "Browser Test Packaging" }).click();
  await staff.getByRole("button", { name: "Approve", exact: true }).click();
  await staff.getByRole("link", { name: "Invite supplier", exact: true }).click();
  await staff.getByRole("button", { name: "Send invitation" }).click();
  await staff.waitForURL((url) => url.pathname === "/console/supplier-invitations" && url.searchParams.has("ok"));
  const token = randomBytes(32).toString("base64url");
  const db = new Database(path.join(data, "trade.db"));
  let vendorId;
  try {
    vendorId = db.prepare("SELECT vendor_id FROM supplier_profiles WHERE email=?").get("supplier@qa.invalid").vendor_id;
    const change = db.prepare("UPDATE supplier_access_tokens SET digest=? WHERE vendor_id=? AND purpose='invite' AND status='Test accepted'")
      .run(createHash("sha256").update(token).digest("hex"), vendorId);
    assert.equal(change.changes, 1);
  } finally {
    db.close();
  }
  const management = web + `/console/vendors/${vendorId}/management`;
  await staff.goto(management);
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
  await form.getByRole("link", { name: "Company profile", exact: true }).first().click();
  await form.getByLabel("Registration, locations").fill("Registered manufacturer in Lahore");
  for (const [name, value] of Object.entries({
    operating_since: "2000-01-01", facility_address: "Industry Road, Lahore",
    registration: "QA-REG", tax_registration: "QA-NTN", city: "Lahore",
    representative: "Browser Test", phone: "03001234567",
  })) await form.locator(`[name="${name}"]`).fill(value);
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await staff.reload();
  await staff.getByText("Registered manufacturer in Lahore").waitFor();
  await form.getByRole("link", { name: "Business documents" }).click();
  await form.getByRole("heading", { name: "Document checklist", exact: true }).waitFor();
  assert.equal(await form.getByText("Required", { exact: true }).count(), 6);
  assert.equal(await form.getByText("Optional", { exact: true }).count(), 3);
  assert.equal(await form.getByRole("button", { name: "Submit for admin review" }).isDisabled(), true);
  const requiredDocuments = [
    ["Business registration", "registration.pdf"], ["Tax registration", "tax.pdf"],
    ["Authorized representative", "authority.pdf"], ["Pakistani manufacturing facility", "facility.pdf"],
    ["Two years of operating history", "history.pdf"], ["Business bank account", "bank.pdf"],
  ];
  for (const [label, name] of requiredDocuments) {
    const card = form.getByRole("heading", { name: label + " Required" }).locator("..");
    await card.locator('input[type="file"]').setInputFiles({
      name, mimeType: "application/pdf", buffer: evidencePdf,
    });
    await card.getByRole("button", { name: "Upload PDF" }).click();
    await card.getByRole("button", { name: "Replace PDF" }).waitFor();
  }
  await form.getByRole("button", { name: "Submit for admin review" }).click();
  await form.getByText("Pending review", { exact: true }).first().waitFor();
  await form.getByRole("link", { name: "Catalog uploads" }).click();
  await form.getByLabel("CSV, XLSX, or PDF catalog up to 2 MB").setInputFiles({
    name: "supplier-catalog.csv", mimeType: "text/csv", buffer: Buffer.from("Product,Category\nBox,Corrugated\n"),
  });
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByText("supplier-catalog.csv", { exact: true }).waitFor();
  await form.getByRole("link", { name: "Replace file" }).click();
  await form.getByRole("heading", { name: "Replace catalog supplier-catalog.csv" }).waitFor();
  await form.getByLabel("CSV, XLSX, or PDF catalog up to 2 MB").setInputFiles({
    name: "supplier-catalog-v2.csv", mimeType: "text/csv", buffer: Buffer.from("Product,Category\nMailer,Folding\n"),
  });
  await form.getByRole("button", { name: "Submit revised version" }).click();
  await form.getByText("supplier-catalog-v2.csv", { exact: true }).waitFor();
  await form.getByRole("link", { name: "View history" }).click();
  await form.getByRole("heading", { name: "Version history for supplier-catalog-v2.csv" }).waitFor();
  assert.equal(await form.getByRole("link", { name: "Download this version" }).count(), 2);
  await form.getByRole("link", { name: "Products", exact: true }).click();
  await form.getByLabel("Title").fill("Browser Test Carton");
  await form.getByLabel("Product SKU").fill("BROWSER-SKU-1");
  await form.getByRole("button", { name: "Save submission" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await form.getByRole("link", { name: "Edit", exact: true }).click();
  await form.getByRole("heading", { name: "Edit Browser Test Carton" }).waitFor();
  assert.equal(await form.getByLabel("Product SKU").inputValue(), "browser-sku-1");
  await form.getByLabel("Material", { exact: true }).fill("Kraft");
  await form.getByRole("button", { name: "Submit revised version" }).click();
  await form.getByText("Kraft", { exact: true }).waitFor();
  await form.getByLabel("Find a record").fill("BROWSER-SKU");
  await form.getByRole("button", { name: "Search", exact: true }).click();
  await form.waitForURL((url) => url.searchParams.get("q") === "BROWSER-SKU");
  await form.getByRole("link", { name: "Add stock", exact: true }).click();
  await form.getByRole("heading", { name: "Stock and pricing" }).waitFor();
  assert.equal(await form.locator('select[name="parent_id"] option:checked').textContent(), "Browser Test Carton");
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
  for (const title of [...requiredDocuments.map(([, name]) => name), "Browser Test Packaging", "Browser Test Carton", "Browser Test Lot"]) {
    const heading = staff.getByRole("heading", { name: title, level: 3 });
    const recordId = (await heading.getAttribute("id")).replace("submission-", "");
    await manager.goto(web + "/console/verification/" + recordId);
    assert.equal(await manager.getByRole("button", { name: "Save reviewer" }).count(), 0);
    if (title === "registration.pdf") {
      const preview = await manager.locator('iframe[title="Document preview"]').getAttribute("src");
      const document = await manager.request.get(web + preview);
      assert.equal(document.status(), 200);
      assert.match(document.headers()["content-type"], /^application\/pdf/);
      assert.deepEqual(await document.body(), evidencePdf);
    }
    if (title === "Browser Test Lot") {
      assert.doesNotMatch(await manager.locator("main").innerText(), /3\.50|Unit price above zero\s*3/);
    }
    await manager.getByRole("button", { name: "Approve", exact: true }).click();
    await manager.getByText("Approved. This item is now verified.", { exact: true }).waitFor();
  }
  await staff.reload();
  const catalog = staff.getByRole("heading", { name: "supplier-catalog-v2.csv", level: 3 }).locator("..");
  await catalog.locator('[name="decision"]').selectOption("Approved");
  await catalog.getByLabel("Review reason").fill("Reviewed in the browser fixture");
  await catalog.getByRole("button", { name: "Save decision" }).click();
  await catalog.getByText(/· Approved/).waitFor();
  const meetingLink = "https://meet.example.test/cardboard";
  await staff.locator('[name="starts_at"]').fill("2099-10-02T10:00");
  await staff.getByLabel("HTTPS meeting link").fill(meetingLink);
  await staff.getByRole("button", { name: "Share meeting in supplier portal" }).click();
  await staff.getByRole("heading", { name: "Onboarding meeting", exact: true, level: 3 }).waitFor();
  assert.equal(await staff.getByRole("link", { name: /Email supplier@qa.invalid/ }).getAttribute("href"), "mailto:supplier@qa.invalid");
  assert.equal(await staff.getByRole("link", { name: /Call 03001234567/ }).getAttribute("href"), "tel:03001234567");
  await form.getByRole("link", { name: "Communications", exact: true }).click();
  assert.equal(await form.getByRole("link", { name: "Join online meeting" }).getAttribute("href"), meetingLink);
  await form.getByRole("link", { name: "Stock and pricing" }).click();
  await staff.goto(web + `/console/vendors/${vendorId}`);
  await staff.getByLabel("Supplier status").selectOption("active");
  await staff.getByRole("button", { name: "Save", exact: true }).click();
  await staff.waitForURL((url) => url.searchParams.get("saved") === "1");
  await staff.goto(web + "/console/verified-inventory");
  await staff.getByRole("link", { name: "Browser Test Carton", exact: true }).click();
  await staff.getByRole("heading", { name: "Buyer catalog", exact: true }).waitFor();
  const lotPath = new URL(staff.url()).pathname;
  await manager.goto(web + lotPath);
  await manager.waitForURL(/denied=1/);
  await finance.goto(web + "/console/verified-inventory");
  const verifiedRow = finance.getByRole("row").filter({ hasText: "Browser Test Carton" });
  await verifiedRow.getByText("3.50 PKR", { exact: true }).waitFor();
  await finance.goto(web + lotPath);
  await finance.waitForURL(/denied=1/);
  await sales.goto(web + "/console/inventory?view=pricing");
  assert.equal(await sales.getByRole("columnheader", { name: "Vendor price", exact: true }).count(), 0);

  const buyer = await browser.newPage();
  buyer.setDefaultTimeout(12000);
  await buyer.goto(web + "/catalog");
  await buyer.getByText(/There are no listings right now/).waitFor();
  await staff.getByLabel("Product name for buyers").fill("Shipping carton");
  await staff.getByRole("button", { name: "Publish to buyer catalog" }).click();
  await staff.getByText("Published to the buyer catalog.", { exact: true }).waitFor();
  await buyer.reload();
  await buyer.getByRole("heading", { name: "Shipping carton" }).waitFor();
  await buyer.getByText("100 × 200 × 300 mm").waitFor();
  assert.doesNotMatch(await buyer.locator("main").innerText(), /Browser Test Packaging|Browser Test Carton|3.50|Warehouse count|Lahore/);
  await buyer.getByRole("link", { name: "Request a quote" }).click();
  await buyer.getByText(/^Quote request for CP-/).waitFor();
  const quoteRef = new URL(buyer.url()).searchParams.get("offer");
  for (const [label, value] of Object.entries({
    "First name": "Offline", "Last name": "Buyer", "Work email": "buyer@qa.invalid", Company: "Fixture Buyer",
  })) await buyer.getByLabel(label, { exact: true }).fill(value);
  await buyer.getByLabel("Country", { exact: true }).selectOption({ label: "United States" });
  await buyer.locator('textarea[name="message"]').fill("Please quote this shipping carton.");
  await buyer.locator('button[type="submit"]').filter({ hasText: /Send request/ }).click();
  await buyer.getByText("Request received.", { exact: true }).waitFor();
  const enquiries = new Database(path.join(data, "trade.db"), { readonly: true });
  try {
    const saved = enquiries.prepare("SELECT message FROM enquiries WHERE email=?").get("buyer@qa.invalid");
    assert.equal(saved.message.replaceAll("\r\n", "\n"), `Catalog reference ${quoteRef}\nPlease quote this shipping carton.`);
  } finally {
    enquiries.close();
  }
  await staff.getByRole("button", { name: "Hide from buyers" }).click();
  await staff.getByText("Listing hidden from buyers.", { exact: true }).waitFor();
  await buyer.goto(web + "/catalog");
  await buyer.getByText(/There are no listings right now/).waitFor();
  await staff.getByRole("button", { name: "Publish to buyer catalog" }).click();
  await staff.getByText("Published to the buyer catalog.", { exact: true }).waitFor();

  await form.getByRole("link", { name: "Edit", exact: true }).click();
  await form.getByRole("heading", { name: "Edit Browser Test Lot" }).waitFor();
  assert.equal(await form.locator('[name="quantity"]').inputValue(), "200");
  await form.locator('[name="quantity"]').fill("100");
  await form.getByRole("button", { name: "Submit revised version" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await staff.goto(web + "/console/verified-inventory");
  await staff.getByText("No verified stock yet").waitFor();
  await buyer.reload();
  await buyer.getByText(/There are no listings right now/).waitFor();
  await form.getByRole("button", { name: "Mark out of stock" }).click();
  await form.getByText("Stock withdrawn from availability.").waitFor();
  await form.getByRole("button", { name: "Sign out" }).click();
  await form.waitForURL(web + "/supplier/login");
  console.log("Supplier browser workflow passed: application, invitation, registration, catalog replacement, product and stock edits, approval, buyer publication and enquiry, withdrawal, and logout.");
} finally {
  await browser?.close();
  for (const child of children) child.kill();
}
