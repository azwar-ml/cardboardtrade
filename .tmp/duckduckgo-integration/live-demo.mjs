import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import Database from 'better-sqlite3';
import { chromium } from 'playwright';

const directory = path.resolve('.tmp/duckduckgo-integration');
const output = path.join(directory, 'live-run.json');
assert.ok(!fs.existsSync(output), 'Inspect the saved run; never submit this demonstration twice.');
const db = new Database(path.resolve('frontend/data/trade.db'), { readonly: true });
const session = db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.active=1 AND u.role='admin' AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session);
assert.equal(db.prepare('SELECT enabled FROM discovery_schedule WHERE id=1').get().enabled, 0);
const digest = createHash('sha256').update('pakistan packaging manufacturer').digest('hex');
const ledgers = db.prepare("SELECT value FROM settings WHERE key LIKE 'discovery.duckduckgo.%'").all().map(r => JSON.parse(r.value));
assert.ok(ledgers.some(l => l.cache[digest]?.results?.length && Date.now() - Date.parse(l.cache[digest].at) < 21600000), 'A fresh genuine saved result set is required. Do not make another live search.');
db.close();
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
  await context.addCookies([{ name: 'cp_session', value: session.token, domain: 'localhost', path: '/', httpOnly: true, sameSite: 'Lax' }]);
  const api = async route => {
    const response = await context.request.get(`http://localhost:3000/api/console/discovery/${route}`);
    assert.ok(response.ok(), await response.text()); return response.json();
  };
  const before = await api('summary');
  assert.equal(before.configuration.search_provider, 'duckduckgo');
  const page = await context.newPage();
  await page.goto('http://localhost:3000/console/admin/agents/supplier-discovery');
  await page.getByText('Ready', { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByLabel('Research mode', { exact: false }).selectOption('automatic');
  await page.getByLabel('Research product', { exact: true }).fill('packaging');
  await page.getByLabel('Research city', { exact: true }).fill('');
  await page.getByLabel('Research keywords', { exact: true }).fill('');
  fs.writeFileSync(output, JSON.stringify({ status: 'Submitting once', search_origin: 'Real SerpApi DuckDuckGo results saved during initial validation; no new search request' }, null, 2));
  const started = page.waitForResponse(r => r.url().endsWith('/api/console/discovery/jobs') && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Run Now', exact: true }).click();
  const response = await started; assert.equal(response.status(), 202);
  const { id } = await response.json();
  const report = { job_id: id, search_origin: 'Genuine saved DuckDuckGo organic results; zero additional search requests/credits for demonstration' };
  fs.writeFileSync(output, JSON.stringify(report, null, 2));
  let job;
  for (let i = 0; i < 180; i++) {
    job = await api(`jobs/${id}`);
    if (!['Running', 'Queued'].includes(job.status)) break;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  report.job = job;
  const after = await api('summary');
  report.summary = after;
  report.extra_search_requests = after.search_usage.used - before.search_usage.used;
  const leads = await api('leads');
  report.suppliers = [];
  for (const lead of leads.items) report.suppliers.push(await api(`leads/${lead.id}`));
  fs.writeFileSync(output, JSON.stringify(report, null, 2));
  assert.equal(report.extra_search_requests, 0);
  assert.equal(after.schedule.enabled, false);
  assert.equal(job.status, 'Completed', JSON.stringify(job));
  assert.ok(job.found > 0, 'At least one genuine new manufacturer should be evidenced.');
  assert.ok(report.suppliers.every(s => s.status === 'Pending Review'));
  await page.reload();
  const supplier = report.suppliers.find(s => s.sources.some(source => source.job_id === id)) || report.suppliers[0];
  await page.getByRole('button', { name: supplier.company, exact: true }).waitFor();
  await page.screenshot({ path: path.join(directory, 'live-suppliers.png'), fullPage: true });
  await page.getByRole('button', { name: supplier.company, exact: true }).click();
  await page.getByRole('dialog', { name: 'Supplier details' }).waitFor();
  await page.screenshot({ path: path.join(directory, 'live-evidence.png'), fullPage: true });
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: `View job #${id}`, exact: true }).click();
  await page.screenshot({ path: path.join(directory, 'live-history.png'), fullPage: true });
  console.log(JSON.stringify({ job: id, status: job.status, new_suppliers: job.found, duplicates: job.duplicates, failures: job.failed, skipped: job.skipped, extra_search_requests: report.extra_search_requests, schedule: after.schedule.status }));
} finally {
  await browser.close();
}
