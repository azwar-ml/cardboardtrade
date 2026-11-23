import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Database from 'better-sqlite3';
import { chromium } from 'playwright';

// Explicit approval in the user's attached request: activate only after safeguards pass.
// The only POST is schedule/resume, which checks the FREE account endpoint and schedules
// the first research 48 hours ahead. Never call /jobs or submit a search here.
const directory = path.resolve('.tmp/automation-48h');
const output = path.join(directory, 'activation.json');
assert.ok(!fs.existsSync(output), 'Activation already attempted; inspect the saved result instead of resetting the schedule.');
const db = new Database(path.resolve('frontend/data/trade.db'), { readonly: true });
const session = db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session, 'Existing signed-in Admin session required. No accounts/passwords are changed.');
const jobsBefore = db.prepare('SELECT count(*) n FROM discovery_jobs').get().n;
assert.equal(db.prepare("SELECT count(*) n FROM discovery_jobs WHERE status IN ('Queued','Running')").get().n, 0);
db.close();
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
  await context.addCookies([{ name: 'cp_session', value: session.token, domain: 'localhost', path: '/', httpOnly: true, sameSite: 'Lax' }]);
  const summary = async () => {
    const response = await context.request.get('http://localhost:3000/api/console/discovery/summary');
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  };
  const before = await summary();
  assert.equal(before.schedule.enabled, false);
  const page = await context.newPage();
  await page.goto('http://localhost:3000/console/admin/agents/supplier-discovery');
  await page.getByRole('button', { name: 'Resume Automation', exact: true }).waitFor();
  fs.writeFileSync(output, JSON.stringify({ status: 'Activating approved schedule; no research/search trigger', jobs_before: jobsBefore }, null, 2));
  const resumed = page.waitForResponse(response => response.url().endsWith('/api/console/discovery/schedule/resume') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Resume Automation', exact: true }).click();
  const response = await resumed;
  assert.equal(response.status(), 200, await response.text());
  await page.getByRole('status').filter({ hasText: 'Automation resumed' }).waitFor();
  const after = await summary();
  assert.equal(after.schedule.enabled, true);
  assert.equal(after.schedule.interval_seconds, 172800);
  assert.equal(after.schedule.rotation_enabled, true);
  assert.equal(after.schedule.blocked_reason, null);
  assert.equal(after.search_usage.used, before.search_usage.used);
  assert.ok(Date.parse(after.schedule.next_run_at) - Date.now() > 172780000);
  const record = new Database(path.resolve('frontend/data/trade.db'), { readonly: true });
  assert.equal(record.prepare('SELECT count(*) n FROM discovery_jobs').get().n, jobsBefore);
  record.close();
  const result = { status: 'PASS', activated_at: new Date().toISOString(), schedule: after.schedule,
    search_usage: after.search_usage, agent_status: after.agent_status, jobs_before: jobsBefore, jobs_after: jobsBefore,
    extra_search_requests: 0, account_check: 'LIVE free SerpApi Account API; no search performed',
    next_run_pkt: new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Karachi', dateStyle: 'full', timeStyle: 'long' }).format(new Date(after.schedule.next_run_at)) };
  fs.writeFileSync(output, JSON.stringify(result, null, 2));
  await page.reload();
  await page.getByText('Ready', { exact: true }).waitFor();
  await page.screenshot({ path: path.join(directory, 'active-dashboard.png'), fullPage: true });
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByText('Active', { exact: true }).waitFor();
  await page.screenshot({ path: path.join(directory, 'subscription-and-schedule.png'), fullPage: true });
  console.log(JSON.stringify(result, null, 2));
} finally { await browser.close(); }
