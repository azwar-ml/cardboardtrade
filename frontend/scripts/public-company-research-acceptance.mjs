import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import Database from "better-sqlite3";
import { chromium } from "playwright";

const origin = "http://localhost:3000";
const backend = "http://127.0.0.1:8000";
const folder = resolve("../deliverables/integration/live-browser");
await mkdir(folder, { recursive: true });
const db = new Database(resolve("data/trade.db"), { readonly: true, fileMustExist: true });
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`)
  .get(new Date().toISOString());
assert.ok(session, "An existing signed-in Admin session is required");
const records = db.prepare(`SELECT l.id,l.company,l.status,l.website,s.id source_id,s.url,s.job_id,s.evidence
  FROM buyer_discovery_leads l JOIN buyer_discovery_sources s ON s.lead_id=l.id
  WHERE s.source_type=? ORDER BY l.id`)
  .all("Verified public company / Potential packaging consumer");
assert.equal(records.length, 2);
const supplier = db.prepare(`SELECT id,job_id,detail FROM discovery_activity
  WHERE action='Public supplier evidence recorded' ORDER BY id`).all();
assert.equal(supplier.length, 2);
db.close();

const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  await context.addCookies([origin, backend].map(url => ({
    name: "cp_session", value: session.token, url, httpOnly: true,
  })));
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", failure => errors.push(failure.message));
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });

  assert.equal((await fetch(backend + "/api/v1/discovery/public-evidence")).status, 401);
  for (const record of records) {
    const response = await context.request.get(backend + "/api/v1/buyer-discovery/leads/" + record.id);
    assert.equal(response.status(), 200);
    const detail = await response.json();
    assert.equal(detail.lead.company, record.company);
    assert.equal(detail.lead.status, "Pending Review");
    assert.equal(detail.lead.website, record.website);
    assert.equal(detail.lead.linked_buyer_id, null);
    assert.deepEqual(detail.lead.duplicate_matches, []);
    assert.equal(detail.sources[0].url, record.url);
    assert.deepEqual(detail.sources[0].evidence, JSON.parse(record.evidence));
    assert.equal(detail.sources[0].job_id, record.job_id);
    assert.equal(detail.activity[0].action, "Lead created");
  }
  const evidenceResponse = await context.request.get(backend + "/api/v1/discovery/public-evidence");
  assert.equal(evidenceResponse.status(), 200);
  const evidence = (await evidenceResponse.json()).items.reverse();
  assert.deepEqual(evidence, supplier.map(row => ({ ...JSON.parse(row.detail), id: row.id, job_id: row.job_id })));

  const route = origin + "/console/admin/agents/";
  await page.goto(route + "buyer-discovery");
  await page.getByRole("button", { name: /Research Candidates/ }).first().click();
  await page.getByRole("heading", { name: "Research Candidates", exact: true }).waitFor();
  await page.getByRole("button", { name: records[0].company, exact: true }).waitFor();
  await page.screenshot({ path: resolve(folder, "buyer-research-candidates.png"), fullPage: true });
  for (const record of records) {
    await page.getByRole("button", { name: record.company, exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Buyer candidate review" });
    await dialog.getByRole("link", { name: record.url, exact: true }).first().waitFor();
    await dialog.getByText(new RegExp("Research #" + record.job_id)).waitFor();
    await dialog.getByText(JSON.parse(record.evidence)[0].summary, { exact: true }).waitFor();
    await page.screenshot({ path: resolve(folder, "buyer-research-" + record.id + ".png") });
    await dialog.getByRole("button", { name: "Close candidate review" }).click();
  }
  await page.reload();
  await page.getByRole("tab", { name: "Buyer Leads", exact: true }).click();
  for (const record of records) await page.getByRole("button", { name: record.company, exact: true }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: resolve(folder, "buyer-research-mobile.png"), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 950 });

  const panels = [
    ["supplier-qualification", "Public supplier evidence"],
    ["supplier-catalog", "Public product families"],
    ["supplier-stock", "Public supplier evidence"],
    ["buyer-matching", "Public product families"],
  ];
  for (const [agentId, heading] of panels) {
    await page.goto(route + agentId);
    await page.getByRole("heading", { name: heading, exact: true }).waitFor();
    await page.getByText("Packages Convertors Limited · RTI Carton", { exact: true }).waitFor();
    await page.getByText(/Workbook .*P032/).waitFor();
    await page.screenshot({ path: resolve(folder, agentId + "-research.png"), fullPage: true });
  }
  for (const agentId of ["buyer-rfq", "buyer-intent"]) {
    await page.goto(route + agentId);
    await page.getByRole("heading", { name: "Buyer research and intake" }).waitFor();
    for (const { company } of records) await page.getByText(company, { exact: true }).waitFor();
    await page.screenshot({ path: resolve(folder, agentId + "-research.png"), fullPage: true });
  }
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({
    leads: records.map(record => ({ id: record.id, source: record.source_id, job: record.job_id })),
    supplierEvidence: evidence.map(item => ({
      id: item.id, job: item.job_id, catalogRow: item.catalog_row?.id,
    })),
    browserErrors: errors,
  }));
} finally {
  await browser.close();
}
