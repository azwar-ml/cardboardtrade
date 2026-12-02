import { chromium } from 'playwright';
import Database from 'better-sqlite3';
import fs from 'node:fs';
import assert from 'node:assert/strict';

const base = 'http://localhost:3000';
const output = '../deliverables/deployment/browser-agent-status';
const db = new Database('data/trade.db', { readonly: true, fileMustExist: true });
const session = db.prepare("SELECT token FROM sessions JOIN users ON users.id=sessions.user_id WHERE role='admin' AND active=1 AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session, 'An active local Admin session is required');
const browser = await chromium.launch();
fs.mkdirSync(output, { recursive: true });

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addCookies([{ name: 'cp_session', value: session.token, url: base, httpOnly: true }]);
  await context.route('**/*', route => ['GET', 'HEAD'].includes(route.request().method()) ? route.continue() : route.abort());
  const page = await context.newPage();
  const tabs = [
    ['Supplier', ['supplier-discovery', 'supplier-qualification', 'supplier-catalog', 'supplier-stock']],
    ['Buyer', ['buyer-discovery', 'buyer-rfq', 'buyer-intent', 'buyer-matching']],
    ['Operations', ['ops-pricing', 'ops-compliance']],
  ];
  await page.goto(`${base}/console/admin/agents`);
  for (const [name, ids] of tabs) {
    await page.getByRole('tab', { name: new RegExp(`^${name}`) }).click();
    for (const id of ids) {
      const scoped = page.locator(`[data-testid="agent-card"][data-agent-id="${id}"]`);
      await scoped.locator('span[title^="Backend connected"]', { hasText: '🟢 Live' }).waitFor();
      assert.equal(await scoped.locator('span[title^="Backend connected"]', { hasText: '🟢 Live' }).count(), 1, `${id} should display one card connectivity badge`);
      assert.equal(await scoped.count(), 1, `${id} card should remain navigable`);
    }
  }
  await page.screenshot({ path: output + '/01-live.png', fullPage: true });

  const summary = '**/api/console/discovery/summary';
  await page.route(summary, route => route.fulfill({ status: 503, json: { detail: 'Controlled connectivity failure' } }));
  await page.goto(`${base}/console/admin/agents`);
  const discovery = page.locator('[data-testid="agent-card"][data-agent-id="supplier-discovery"]');
  await discovery.locator('span[title^="The dashboard could not connect"]', { hasText: 'Offline' }).waitFor();
  await page.screenshot({ path: output + '/02-offline.png', fullPage: true });
  await page.unroute(summary);
  console.log('Verified consistent Live connectivity badges on 10 Control Center cards and Offline fallback.');
} finally {
  await browser.close();
  db.close();
}
