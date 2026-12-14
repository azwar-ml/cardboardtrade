import assert from "node:assert/strict";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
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
  ...process.env, TRADE_DATA_DIR: data, AGENTS_API_URL: api, BACKEND_URL: api, STOCK_QA_DIST_DIR: process.env.STOCK_QA_DIST_DIR ?? ".next-stock-qa",
  SUPPLIER_EMAIL_MODE: "test", SUPPLIER_PUBLIC_URL: web, CARDBOARD_RECOVERY_MODE: "1",
  CARDBOARD_SERVICES: "supplier_portal,catalog,operations,buyer_rfq", CARDBOARD_WORKERS: "none",
  CARDBOARD_DISABLE_PROVIDERS: "1", RESEND_API_KEY: "", SERPAPI_API_KEY: "", STOCK_EMAIL_MODE: "mock", PYTHONDONTWRITEBYTECODE: "1",
};

const children = [];
function start(command, args, cwd) {
  const child = spawn(command, args, { cwd, env, stdio: "inherit", windowsHide: true });
  child.on("error", (error) => console.error(error.message));
  children.push(child);
}
async function stop(child) {
  if (!child.pid || child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, "exit");
  child.kill();
  await exited;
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
  run(python, ["-m", "agents.export_quotes.migration", "--database", path.join(data, "trade.db")], backend);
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
  assert.equal((await form.goto(web + "/become-a-supplier")).status(), 404);

  const staff = await browser.newPage();
  staff.setDefaultTimeout(12000);
  await staff.goto(web + "/console/login");
  await staff.getByLabel("Email").fill("admin@qa.invalid");
  await staff.getByLabel("Password").fill("qa-admin-pass");
  await staff.getByRole("button", { name: "Sign in" }).click();
  await staff.waitForURL(web + "/console");
  assert.equal((await staff.request.post(web + "/api/console/operations/csrf-probe", { data: {} })).status(), 403,
    "same-origin console proxy must reject mutations with no Origin header");
  for (const label of ["Demo buyers", "Demo stock lots", "Controlled test records"]) {
    assert.equal(await staff.getByText(label, { exact: true }).count(), 0);
  }
  const fixture = new Database(path.join(data, "trade.db"));
  try {
    fixture.prepare("INSERT INTO buyers(name,country,is_demo) VALUES(?,?,1)").run("Synthetic archive buyer", "United States");
  } finally {
    fixture.close();
  }
  await staff.goto(web + "/console/buyers");
  await staff.getByRole("heading", { name: "No buyers yet" }).waitFor();
  assert.equal(await staff.getByText("Synthetic archive buyer", { exact: true }).count(), 0);
  assert.equal(await staff.locator('select[name="elig"] option[value="demo"]').count(), 0);
  await staff.goto(web + "/console/admin/users");
  async function addRole(name, email, role, password) {
    const addUser = staff.getByRole("button", { name: "Add user" }).locator("..");
    await addUser.getByPlaceholder("Full name").fill(name);
    await addUser.getByPlaceholder("Email", { exact: true }).fill(email);
    await addUser.locator('select[name="role"]').selectOption(role);
    await addUser.getByPlaceholder("Password (8+ chars)").fill(password);
    await addUser.getByRole("button", { name: "Add user" }).click();
    await staff.getByText(name, { exact: true }).waitFor();
  }
  const financePassword = "qa-finance-" + randomBytes(96).toString("hex");
  await addRole("QA Supplier Manager", "manager@qa.invalid", "supplier_manager", "qa-role-pass");
  await addRole("QA Finance", "finance@qa.invalid", "finance", financePassword);

  async function consoleUser(email, password, destination) {
    const page = await browser.newPage();
    page.setDefaultTimeout(12000);
    await page.goto(web + "/console/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL(web + destination);
    return page;
  }
  const [manager, finance, sales] = await Promise.all([
    consoleUser("manager@qa.invalid", "qa-role-pass", "/console/verification/suppliers"),
    consoleUser("finance@qa.invalid", financePassword, "/console/inventory"),
    consoleUser("sales@qa.invalid", "qa-sales-pass", "/console/buyers"),
  ]);
  for (const page of [manager, sales]) {
    assert.equal((await page.request.get(web + "/api/console/inventory/export")).status(), 403);
  }
  assert.equal((await staff.request.get(web + "/api/console/inventory/export")).status(), 200);
  assert.equal((await finance.request.get(web + "/api/console/inventory/export")).status(), 200);
  await manager.goto(web + "/console/verification");
  await manager.getByRole("heading", { name: "Verification Center" }).waitFor();
  await sales.goto(web + "/console/verification");
  await sales.waitForURL(/denied=1/);
  await finance.goto(web + "/console/admin/users");
  await finance.waitForURL(/denied=1/);

  const staffSession = (await staff.context().cookies()).find(cookie => cookie.name === "cp_session").value;
  const application = {
    company: "Browser Test Packaging", representative: "Browser Test", email: "supplier@qa.invalid",
    phone: "03001234567", address: "Industry Road", city: "Lahore", business_type: "Manufacturer",
    categories: "Shipping cartons", country: "Pakistan",
  };
  const applicationUrl = api + "/api/v1/supplier-onboarding/applications";
  assert.equal((await form.request.post(applicationUrl, { data: application })).status(), 401);
  assert.equal((await staff.request.post(applicationUrl, { data: application, headers: { Cookie: "cp_session=" + staffSession } })).status(), 201);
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
  await form.waitForURL(web + "/login?account=supplier&ready=1");
  await form.getByLabel("Email").fill("supplier@qa.invalid");
  await form.getByLabel("Password").fill(password);
  await form.getByRole("button", { name: "Sign in" }).click();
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
  const registration = staff.getByRole("heading", { name: "registration.pdf", level: 3 });
  const registrationId = (await registration.getAttribute("id")).replace("submission-", "");
  await manager.goto(web + "/console/verification/" + registrationId);
  await manager.getByText("This page could not be found.", { exact: true }).waitFor();
  assert.equal(await manager.locator('iframe[title="Document preview"]').count(), 0);
  await staff.goto(web + "/console/vendors/" + vendorId);
  await staff.locator('input[name="city"]').fill("Lahore");
  await staff.locator('select[name="am"]').selectOption({ label: "QA Supplier Manager" });
  await staff.getByRole("button", { name: "Save", exact: true }).click();
  await staff.waitForURL((url) => url.searchParams.get("saved") === "1");
  await staff.goto(management);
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
  await staff.getByRole("heading", { name: "Lot details", exact: true }).waitFor();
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
  await buyer.goto(web);
  const publicText = await buyer.locator("body").innerText();
  assert.doesNotMatch(publicText, /supplier|vendors?|factories|mills|two sides|buy and sell|something else/i);
  assert.equal(await buyer.locator('a[href="/buyer"], a[href^="/login"], a[href^="/supplier"]').count(), 0);
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await mobile.goto(web);
  await mobile.getByRole("button", { name: "Open menu" }).click();
  const mobileNav = mobile.getByRole("navigation", { name: "Mobile" });
  await mobileNav.waitFor();
  assert.equal(await mobileNav.locator('a[href^="/supplier"], a[href="/become-a-supplier"], a[href^="/login"]').count(), 0);
  await mobile.close();
  await buyer.goto(web + "/catalog");
  await buyer.waitForURL(web + "/#contact");
  await buyer.getByRole("heading", { name: "Request a packaging quote" }).waitFor();
  assert.equal((await fetch(api + "/api/v1/supplier-portal/public/buyer-listings")).status, 410);
  assert.equal((await fetch(api + "/api/v1/buyer-portal/register", { method: "POST" })).status, 410);
  assert.doesNotMatch(await buyer.locator("main").innerText(), /Browser Test Packaging|Browser Test Carton|3.50|Browse catalog/);
  for (const [label, value] of Object.entries({
    "First name": "Offline", "Last name": "Buyer", "Work email": "buyer@qa.invalid", Company: "Fixture Buyer",
  })) await buyer.getByLabel(label, { exact: true }).fill(value);
  await buyer.getByLabel("Country", { exact: true }).selectOption({ label: "United States" });
  await buyer.locator('textarea[name="message"]').fill("Please quote this shipping carton.");
  await buyer.locator('button[type="submit"]').filter({ hasText: /Send request/ }).click();
  await buyer.getByText("Request received.", { exact: true }).waitFor();

  const reference = (await buyer.getByRole("status").innerText()).match(/CP-[0-9]{6}-[A-F0-9]{10}/)[0];
  await buyer.goto(web + "/buyer");
  await buyer.waitForURL(web + "/#contact");
  await sales.goto(web + "/console/buyer-conversations/access");
  await sales.waitForURL(/denied=1/);
  await manager.goto(web + "/console/buyer-conversations/access");
  const invite = manager.getByRole("button", { name: "Create invitation link" });
  await manager.getByLabel("Company name").fill("Buyer Quote Fixture");
  await manager.getByLabel("Delivery country").fill("US");
  await manager.getByLabel("Business email").fill("buyer@qa.invalid");
  await manager.getByLabel("Quote request reference (optional)").fill(reference);
  await invite.click();
  const access = manager.getByLabel("Buyer invitation link");
  await access.waitFor();
  await buyer.goto(await access.inputValue());
  await buyer.getByLabel("Password", { exact: true }).fill("buyer-test-password");
  await buyer.getByLabel("Confirm password").fill("buyer-test-password");
  await buyer.getByRole("button", { name: "Set password" }).click();
  await buyer.waitForURL(web + "/login?account=buyer&ready=1");
  await buyer.getByLabel("Email").fill("buyer@qa.invalid");
  await buyer.getByLabel("Password").fill("buyer-test-password");
  await buyer.getByRole("button", { name: "Sign in" }).click();
  await buyer.waitForURL(web + "/buyer");
  const enquiryThread = buyer.getByRole("link", { name: /^RFQ-/ });
  await enquiryThread.waitFor();
  const threadPath = await enquiryThread.getAttribute("href");
  await enquiryThread.click();
  await buyer.getByLabel("PDF document, up to 5 MB").setInputFiles({ name: "specification.pdf", mimeType: "application/pdf", buffer: evidencePdf });
  await buyer.getByRole("button", { name: "Share document" }).click();
  const document = buyer.getByRole("link", { name: "specification.pdf" });
  await document.waitFor();
  await buyer.getByText("Pending review", { exact: true }).waitFor();
  const download = await document.getAttribute("href");
  assert.equal((await buyer.request.get(web + download)).status(), 200);
  assert.equal((await form.request.get(web + download)).status(), 401);
  await manager.goto(web + "/console/buyer-conversations/" + threadPath.split("/").at(-1));
  await manager.getByRole("link", { name: "specification.pdf" }).waitFor();
  const documentRow = manager.getByRole("listitem").filter({ hasText: "specification.pdf" });
  await documentRow.getByLabel("Decision").selectOption("changes_requested");
  await documentRow.getByLabel("Note for the buyer").fill("Please include final artwork.");
  await documentRow.getByRole("button", { name: "Save document review" }).click();
  await documentRow.locator("p").filter({ hasText: /^Changes requested$/ }).waitFor();
  await buyer.reload();
  await buyer.getByText("Please include final artwork.", { exact: true }).waitFor();
  await buyer.getByLabel("PDF document, up to 5 MB").setInputFiles({ name: "final-artwork.pdf", mimeType: "application/pdf", buffer: evidencePdf });
  await buyer.getByRole("button", { name: "Share document" }).click();
  const revisedBuyerDocument = buyer.getByRole("listitem").filter({ hasText: "final-artwork.pdf" });
  await revisedBuyerDocument.getByText("Pending review", { exact: true }).waitFor();
  await manager.reload();
  const revisedStaffDocument = manager.getByRole("listitem").filter({ hasText: "final-artwork.pdf" });
  await revisedStaffDocument.getByLabel("Decision").selectOption("approved");
  await revisedStaffDocument.getByRole("button", { name: "Save document review" }).click();
  await revisedStaffDocument.locator("p").filter({ hasText: /^Approved$/ }).waitFor();
  await buyer.reload();
  await revisedBuyerDocument.getByText("Approved", { exact: true }).waitFor();
  await buyer.getByLabel("PDF document, up to 5 MB").setInputFiles({ name: "existing-supplier-quote.pdf", mimeType: "application/pdf", buffer: evidencePdf });
  await buyer.getByRole("button", { name: "Share document" }).click();
  const buyerPriceDocument = buyer.getByRole("listitem").filter({ hasText: "existing-supplier-quote.pdf" });
  await buyerPriceDocument.getByText("Pending review", { exact: true }).waitFor();
  await manager.reload();
  const staffPriceDocument = manager.getByRole("listitem").filter({ hasText: "existing-supplier-quote.pdf" });
  await staffPriceDocument.getByLabel("Decision").selectOption("approved");
  await staffPriceDocument.getByRole("button", { name: "Save document review" }).click();
  await staffPriceDocument.locator("p").filter({ hasText: /^Approved$/ }).waitFor();
  const conversationUrl = web + "/console/buyer-conversations/" + threadPath.split("/").at(-1);
  await manager.goto(conversationUrl);
  assert.equal(await manager.getByRole("heading", { name: "Buyer price evidence" }).count(), 0);
  await staff.goto(conversationUrl);
  await staff.getByRole("heading", { name: "Buyer price evidence" }).waitFor();
  await staff.getByLabel("Buyer document (must be approved)").selectOption({ label: "existing-supplier-quote.pdf" });
  await staff.getByLabel("Source title or reference").fill("Buyer supplied existing supplier quote");
  await staff.getByLabel("Product description").fill("Corrugated shipping carton");
  await staff.getByLabel("Product specification").fill("5 ply, 400 x 300 x 250 mm");
  await staff.getByLabel("Order quantity").fill("1000");
  await staff.getByLabel("Quantity unit").fill("pieces");
  await staff.getByLabel("Total price").fill("850.00");
  await staff.getByLabel("Currency").fill("GBP");
  await staff.getByLabel("Delivery basis").selectOption("DDP");
  await staff.getByLabel("Price observed on").fill(new Date().toISOString().slice(0, 10));
  await staff.getByRole("button", { name: "Record price evidence" }).click();
  const priceCard = staff.locator("article").filter({ hasText: "Buyer supplied existing supplier quote" });
  await priceCard.getByText("pending review", { exact: true }).waitFor();
  async function assignStaff(label) {
    await staff.getByLabel("Assigned staff").selectOption({ label });
    const [saved] = await Promise.all([
      staff.waitForResponse(response =>
        response.url() === conversationUrl && response.request().method() === "POST"),
      staff.getByRole("button", { name: "Save assignment" }).click(),
    ]);
    assert.equal(saved.status(), 200);
  }
  await assignStaff("QA Sales");
  await sales.goto(conversationUrl);
  await sales.getByRole("heading", { name: "Buyer price evidence" }).waitFor();
  const salesPriceCard = sales.locator("article").filter({ hasText: "Buyer supplied existing supplier quote" });
  await salesPriceCard.getByLabel("Review note").fill("Checked the buyer-provided document.");
  await salesPriceCard.getByRole("button", { name: "Approve evidence" }).click();
  await sales.getByText("approved", { exact: true }).waitFor();
  await staff.goto(conversationUrl);
  await assignStaff("QA Supplier Manager");
  console.log("Buyer price evidence stayed staff-only, linked an approved buyer PDF, and required a second staff reviewer.");
  await buyer.getByRole("listitem").filter({ hasText: "specification.pdf" }).getByText("Changes requested", { exact: true }).waitFor();
  await manager.getByLabel("Delivery status").selectOption("In transit");
  await manager.getByLabel("Tracking reference").fill("TEST-SHIP-1");
  await manager.getByRole("button", { name: "Post delivery update" }).click();
  await manager.getByText("Tracking reference TEST-SHIP-1", { exact: true }).waitFor();
  await buyer.reload();
  await buyer.getByText("Tracking reference TEST-SHIP-1", { exact: true }).waitFor();
  await manager.getByLabel("PDF document, up to 5 MB").setInputFiles({ name: "proof-of-delivery.pdf", mimeType: "application/pdf", buffer: evidencePdf });
  await manager.getByRole("button", { name: "Share document" }).click();
  await manager.getByRole("link", { name: "proof-of-delivery.pdf" }).waitFor();
  await manager.getByLabel("Delivery status").selectOption("Delivered");
  await manager.getByLabel("Proof of delivery", { exact: true }).selectOption({ label: "proof-of-delivery.pdf" });
  await manager.getByRole("button", { name: "Post delivery update" }).click();
  const deliveryTimeline = buyer.locator("section").filter({ has: buyer.getByRole("heading", { name: "Delivery updates" }) });
  await manager.locator("strong").filter({ hasText: /^Delivered$/ }).waitFor();
  await buyer.reload();
  const proof = deliveryTimeline.getByRole("link", { name: "proof-of-delivery.pdf" });
  await proof.waitFor();
  const proofDownload = web + await proof.getAttribute("href");
  assert.deepEqual(await (await buyer.request.get(proofDownload)).body(), evidencePdf);
  assert.equal((await form.request.get(proofDownload)).status(), 401);
  await buyer.goto(web + "/buyer");
  const textRequest = buyer.getByRole("heading", { name: "Describe what you need" }).locator("..");
  await textRequest.getByLabel("Packaging type").fill("Shipping box");
  await textRequest.getByLabel("Full delivery address including country").fill("1 Trade Lane, New York, US");
  await textRequest.getByLabel("Requirements or questions").fill("Please advise the best material.");
  await textRequest.getByRole("button", { name: "Submit quote request" }).click();
  await buyer.getByRole("status").getByText(/Quote request RFQ-.* received/).waitFor();

  const boxRequest = buyer.getByRole("heading", { name: "Design a box in 3D" }).locator("..");
  await boxRequest.getByLabel("Packaging type").fill("Custom carton");
  await boxRequest.getByLabel("Material, if known").fill("Kraft");
  await boxRequest.getByLabel("Length", { exact: true }).fill("420");
  await boxRequest.getByLabel("Quantity (pieces)").fill("100");
  await boxRequest.getByLabel("Full delivery address including country").fill("1 Trade Lane, New York, US");
  await boxRequest.getByRole("button", { name: "Submit quote request" }).click();
  await buyer.getByRole("status").getByText(/Quote request RFQ-.* received/).waitFor();
  const requests = buyer.getByRole("main").getByRole("link", { name: /^RFQ-/ });
  await requests.nth(2).waitFor();
  assert.equal(await requests.count(), 3);
  const queue = await staff.request.get(web + "/api/console/buyer-rfq/rfqs");
  assert.equal(queue.status(), 200);
  const incoming = (await queue.json()).items.filter(item => item.buyer_company === "Buyer Quote Fixture");
  assert.equal(incoming.length, 2);
  assert(incoming.every(item => item.lifecycle === "Needs Review"));
  const enquiries = new Database(path.join(data, "trade.db"), { readonly: true });
  try {
    const saved = enquiries.prepare("SELECT message FROM enquiries WHERE email=?").get("buyer@qa.invalid");
    assert.equal(saved.message, "Please quote this shipping carton.");
    const drafts = enquiries.prepare("SELECT draft_json FROM buyer_rfq_extractions WHERE parser='buyer_portal'").all()
      .map(row => JSON.parse(row.draft_json).line_items[0]);
    assert.deepEqual(drafts.find(item => item.product_name === "Custom carton").dimensions,
      { length_mm: 420, width_mm: 200, height_mm: 150 });
    assert.deepEqual(drafts.find(item => item.product_name === "Shipping box").dimensions, {});
  } finally {
    enquiries.close();
  }

  await form.getByRole("link", { name: "Edit", exact: true }).click();
  await form.getByRole("heading", { name: "Edit Browser Test Lot" }).waitFor();
  assert.equal(await form.locator('[name="quantity"]').inputValue(), "200");
  await form.locator('[name="quantity"]').fill("100");
  await form.getByRole("button", { name: "Submit revised version" }).click();
  await form.getByRole("status").getByText("Submission saved.").waitFor();
  await staff.goto(web + "/console/verified-inventory");
  await staff.getByText("No verified stock yet").waitFor();
  await form.getByRole("button", { name: "Mark out of stock" }).click();
  await form.getByText("Stock withdrawn from availability.").waitFor();
  await form.getByRole("button", { name: "Sign out" }).click();
  await form.waitForURL(web + "/login?account=supplier");

  await manager.goto(web + "/console/verification/suppliers");
  for (const [label, value] of Object.entries({
    "Company name": "Manager Invited Supplier",
    "Business email": "manager-invited@qa.invalid",
    "City in Pakistan": "Lahore",
    "Facility address": "25 Example Industrial Estate",
    "How you verified this facility": "Reviewed the facility registration.",
  })) await manager.getByLabel(label, { exact: true }).fill(value);
  await manager.getByRole("button", { name: "Create supplier" }).click();
  await manager.getByText("Supplier created. Issue the account invitation below.").waitFor();
  const inviteRow = manager.getByRole("listitem").filter({ hasText: "Manager Invited Supplier" });
  await inviteRow.getByRole("button", { name: "Create invitation link" }).click();
  const invitation = inviteRow.getByLabel("Supplier invitation link");
  await invitation.waitFor();
  const setupUrl = new URL(await invitation.inputValue());
  assert.equal(setupUrl.origin, web);
  assert.equal(setupUrl.pathname, "/supplier/register");
  await form.goto(setupUrl.toString());
  await form.getByLabel("Password").fill(password);
  await form.getByRole("button", { name: "Continue" }).click();
  await form.waitForURL(web + "/login?account=supplier&ready=1");
  await form.getByLabel("Email").fill("manager-invited@qa.invalid");
  await form.getByLabel("Password").fill(password);
  await form.getByRole("button", { name: "Sign in" }).click();
  await form.waitForURL(web + "/supplier/dashboard");
  assert.equal((await form.request.get(web + "/api/console/inventory/export")).status(), 401);
  console.log("Manager issued a private invitation and the supplier used the shared login without gaining console access.");

  await buyer.getByRole("button", { name: "Sign out" }).click();
  await buyer.waitForURL(web + "/login?account=buyer");
  await buyer.getByLabel("Email").fill("buyer@qa.invalid");
  await buyer.getByLabel("Password").fill("buyer-test-password");
  await buyer.getByRole("button", { name: "Sign in" }).click();
  await buyer.waitForURL(web + "/buyer");
  await buyer.getByRole("link", { name: /^RFQ-/ }).nth(1).waitFor();
  await finance.goto(web + "/console/finance");
  await finance.getByText("No accepted quotations on this page.").waitFor();
  const quoteReference = "QUOTE-" + randomBytes(8).toString("hex").toUpperCase();
  const quoteFixture = new Database(path.join(data, "trade.db"));
  const rfq = threadPath.split("/").at(-1);
  const confirmedOn = new Date().toISOString().slice(0, 10);
  try {
    const now = new Date().toISOString();
    const actor = quoteFixture.prepare("SELECT id FROM users WHERE role='admin'").get().id;
    const exportRecord = quoteFixture.prepare("INSERT INTO export_records(kind,payload,fingerprint,status,actor_id,created_at) VALUES(?,?,?,?,?,?)");
    const product = "Fixture carton";
    const terms = { product, quantity: 100, unit: "pcs", currency: "USD", total: "112.00",
      incoterm: "DAP", delivery_location: "1 Test Trade Lane, New York, US", ship_date: "2099-01-10", valid_until: "2099-01-31" };
    const providerId = exportRecord.run("provider", JSON.stringify({ legal_name: "Private test forwarder" }),
      "provider-" + quoteReference, "Approved", actor, now).lastInsertRowid;
    const freightId = exportRecord.run("freight", JSON.stringify({
      provider_id: providerId, shipment: { ...terms, mode: "sea_lcl" }, quoted_at: "2025-01-01",
      valid_until: terms.valid_until, charges: [{ category: "delivery", payer: "seller" }],
    }), "freight-" + quoteReference, "Verified", actor, now).lastInsertRowid;
    const buyerId = quoteFixture.prepare("INSERT INTO buyers(name,country) VALUES('Fixture buyer','US')").run().lastInsertRowid;
    const requirementId = quoteFixture.prepare(`INSERT INTO buyer_match_requirements
      (buyer_id,source_type,source_id,source_key,source_version,payload,normalized,status,created_by,created_at)
      VALUES(?,'rfq',?,'fixture:0','1',?,'{}','Ready',?,?)`).run(buyerId, rfq, JSON.stringify({ product }), actor, now).lastInsertRowid;
    const jobId = quoteFixture.prepare(`INSERT INTO buyer_match_jobs
      (requirement_id,fingerprint,snapshot,inventory_version,policy,status,actor_id,created_at)
      VALUES(?,?,'{}','fixture','{}','Completed',?,?)`).run(requirementId, quoteReference, actor, now).lastInsertRowid;
    const shortlistId = quoteFixture.prepare(`INSERT INTO buyer_match_shortlists
      (job_id,payload,status,created_by,created_at,fingerprint)
      VALUES(?,'{}','Approved',?,?,?)`).run(jobId, actor, now, quoteReference).lastInsertRowid;
    const sold = exportRecord.run("sales", JSON.stringify({ draft: { freight_id: freightId, shortlist_id: shortlistId } }),
      quoteReference, "Approved", actor, now);
    quoteFixture.prepare(`INSERT INTO buyer_portal_quotes
      (reference,rfq_id,export_id,published_by,payload,published_at,response,responded_at)
      VALUES(?,?,?,?,?,?,'accepted',?)`).run(quoteReference, rfq, sold.lastInsertRowid, actor,
        JSON.stringify(terms), now, now);
    quoteFixture.prepare(`INSERT OR IGNORE INTO buyer_portal_request_staff(rfq_id,user_id)
      SELECT ?,id FROM users WHERE role='supplier_manager' LIMIT 1`).run(rfq);
  } finally {
    quoteFixture.close();
  }
  const ledgerPath = web + "/console/finance/" + quoteReference;
  await sales.goto(ledgerPath);
  await sales.waitForURL(/denied=1/);
  await manager.goto(ledgerPath);
  await manager.waitForURL(/denied=1/);
  await finance.reload();
  await finance.getByRole("link", { name: quoteReference }).click();
  await finance.getByLabel("Invoice number").fill("INV-BROWSER-001");
  await finance.getByLabel("Issue date").fill("2025-01-01");
  await finance.getByLabel("Due date").fill("2025-02-01");
  await finance.getByRole("button", { name: "Record invoice" }).click();
  await finance.getByRole("heading", { name: "Invoice INV-BROWSER-001" }).waitFor();
  await finance.getByLabel("Receipt reference").fill("BANK-BROWSER-001");
  await finance.getByLabel("Amount received (USD)").fill("45.10");
  await finance.getByLabel("Receipt date").fill("2025-01-02");
  await finance.getByRole("button", { name: "Record payment" }).click();
  await finance.getByText("USD 66.90", { exact: true }).waitFor();
  await staff.goto(ledgerPath);
  await staff.getByText("BANK-BROWSER-001 · USD 45.10", { exact: true }).waitFor();
  await staff.getByText("Correct this payment entry", { exact: true }).click();
  await staff.getByLabel("Reason for correction").fill("Receipt was recorded on the wrong invoice.");
  await staff.getByRole("button", { name: "Reverse entry" }).click();
  await staff.getByText("Entry reversed. Receipt was recorded on the wrong invoice.", { exact: true }).waitFor();
  await finance.reload();
  await finance.getByText("USD 0.00", { exact: true }).waitFor();
  console.log("Finance and Super Admin recorded and corrected invoice payments. Sales and Supplier Manager were denied.");
  await manager.goto(web + "/console/buyer-conversations/" + rfq);
  await manager.getByLabel("Carrier booking number").fill("PRIVATE-BOOKING-100");
  await manager.getByLabel("Karachi export hub").selectOption("Port Qasim");
  await manager.getByLabel("Confirmed on").fill(confirmedOn);
  await manager.getByLabel("Internal booking evidence reference").fill("Private carrier confirmation");
  await manager.getByRole("button", { name: "Record booking" }).click();
  await manager.getByRole("heading", { name: quoteReference + " · Booked" }).waitFor();
  for (const stage of ["Picked up", "Export cleared", "In transit", "Arrived at destination", "Released at destination", "Out for delivery"]) {
    const release = stage === "Released at destination";
    await manager.getByLabel(release ? "Customs clearance reference" : "Internal handoff evidence reference").fill("Private handoff");
    if (release) await manager.getByLabel("Carrier release reference").fill("Private carrier release");
    await manager.getByRole("button", { name: "Post shipment milestone" }).click();
    await manager.getByRole("heading", { name: quoteReference + " · " + stage }).waitFor();
  }
  await manager.getByLabel("Shipment proof of delivery", { exact: true }).selectOption({ label: "proof-of-delivery.pdf" });
  await manager.getByRole("button", { name: "Post shipment milestone" }).click();
  await manager.getByRole("heading", { name: quoteReference + " · Delivered" }).waitFor();
  await buyer.goto(web + threadPath);
  await buyer.getByText("Shipment for " + quoteReference, { exact: true }).first().waitFor();
  const buyerTimeline = buyer.locator("section").filter({ has: buyer.getByRole("heading", { name: "Delivery updates" }) });
  const deliveredBooking = buyerTimeline.getByRole("listitem").filter({ hasText: "Shipment for " + quoteReference })
    .filter({ hasText: "proof-of-delivery.pdf" });
  await deliveredBooking.getByText("Delivered", { exact: true }).waitFor();
  assert.doesNotMatch(await buyer.locator("main").innerText(), /Private (test forwarder|handoff|carrier)|PRIVATE-BOOKING-100/);
  console.log("Karachi booking and all shipment handoffs passed with the private references hidden from the buyer.");
  console.log("Supplier browser workflow passed: application, invitation, registration, catalog replacement, product and stock edits, approval, sales-only enquiry, private buyer setup, PDF sharing, delivery updates, buyer RFQs, withdrawal, and logout.");
} finally {
  try {
    await browser?.close();
  } finally {
    await Promise.all(children.map(stop));
    fs.rmSync(data, { recursive: true, force: true });
  }
}
