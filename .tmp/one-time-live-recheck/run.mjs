import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Database from 'better-sqlite3';
import { chromium } from 'playwright';

// Explicit user approval: exactly one live recheck. Never write schedule settings.
const directory = path.resolve('.tmp/one-time-live-recheck');
const output = path.join(directory, 'run.json');
assert.ok(fs.existsSync(path.join(directory, 'trade.before.db')));
assert.ok(!fs.existsSync(output), 'Run already started: inspect its saved ID; do not submit again.');
const base = 'http://localhost:3000';
const d = new Database(path.resolve('frontend/data/trade.db'), { readonly: true });
const session = d.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.active=1 AND u.role='admin' AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session, 'An existing signed-in Admin session is required.');
assert.equal(d.prepare('SELECT enabled FROM discovery_schedule WHERE id=1').get().enabled, 0);
assert.equal(d.prepare("SELECT count(*) n FROM discovery_jobs WHERE status IN ('Queued','Running')").get().n, 0);
d.close();
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
  await context.addCookies([{ name: 'cp_session', value: session.token, domain: 'localhost', path: '/', httpOnly: true, sameSite: 'Lax' }]);
  const request = async (route, body) => {
    const response = await context.request[body === undefined ? 'get' : 'post'](`${base}/api/console/discovery/${route}`, body === undefined ? {} : { data: body });
    const result = await response.json();
    assert.ok(response.ok(), `${response.status()}: ${JSON.stringify(result)}`);
    return result;
  };
  const summary = await request('summary');
  assert.equal(summary.schedule.enabled, false);
  assert.ok(summary.configuration.allowed_domains.includes('cbi.com.pk'));
  const payload = { mode: 'seeds', seed_urls: ['https://www.cbi.com.pk/'], product: 'corrugated', city: 'Lahore', keywords: '', source_permission_confirmed: true };
  // Record intent first. A failed/ambiguous request must be inspected, never retried automatically.
  const report = { submitted_at: new Date().toISOString(), payload, schedule_changes: 'NONE', status: 'Submitting exactly once' };
  fs.writeFileSync(output, JSON.stringify(report, null, 2));
  const started = await request('jobs', payload);
  report.job_id = started.id;
  report.status = 'Queued';
  fs.writeFileSync(output, JSON.stringify(report, null, 2));
  let job;
  for (let i = 0; i < 120; i++) {
    job = await request(`jobs/${started.id}`);
    if (!['Queued', 'Running'].includes(job.status)) break;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  report.job = job;
  report.status = job.status;
  const final = await request('summary');
  assert.equal(final.schedule.enabled, false);
  report.schedule = final.schedule;
  const leads = await request('leads?q=Corruboard');
  report.suppliers = [];
  for (const lead of leads.items) report.suppliers.push(await request(`leads/${lead.id}`));
  fs.writeFileSync(output, JSON.stringify(report, null, 2));
  assert.equal(job.status, 'Completed', JSON.stringify(job));
  assert.equal(job.found, 0);
  assert.equal(job.duplicates, 1);
  assert.equal(job.failed, 0);
  assert.equal(leads.total, 1);
  assert.equal(leads.items[0].status, 'Pending Review');
  const page = await context.newPage();
  await page.goto(`${base}/console/admin/agents/supplier-discovery`);
  await page.getByRole('button', { name: 'Corruboard Industries', exact: true }).waitFor();
  await page.screenshot({ path: path.join(directory, 'supplier-table.png'), fullPage: true });
  await page.getByRole('button', { name: 'Corruboard Industries', exact: true }).click();
  await page.getByRole('dialog', { name: 'Supplier details' }).waitFor();
  await page.screenshot({ path: path.join(directory, 'supplier-evidence.png'), fullPage: true });
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: `View job #${started.id}`, exact: true }).click();
  await page.screenshot({ path: path.join(directory, 'job-history.png'), fullPage: true });
  console.log(JSON.stringify({ job_id: started.id, status: job.status, new_suppliers: job.found, duplicate_rechecked: job.duplicates, failures: job.failed, schedule: final.schedule.status }));
} finally {
  await browser.close();
}
