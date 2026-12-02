import { chromium } from 'playwright';
import Database from 'better-sqlite3';
import fs from 'node:fs';
import assert from 'node:assert/strict';

const base = 'http://localhost:3000';
const output = '../deliverables/deployment/browser-email-rfq';
const db = new Database('data/trade.db', { readonly: true, fileMustExist: true });
const session = db.prepare("SELECT token FROM sessions JOIN users ON users.id=sessions.user_id WHERE role='admin' AND active=1 AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session, 'An active local Admin session is required');
const original = {
  messages: db.prepare('SELECT count(*) count FROM stock_messages').get().count,
  drafts: db.prepare('SELECT count(*) count FROM email_drafts').get().count,
  approvals: db.prepare('SELECT count(*) count FROM email_approvals').get().count,
  rfqs: db.prepare('SELECT count(*) count FROM buyer_rfqs').get().count,
};
const browser = await chromium.launch();
fs.mkdirSync(output, { recursive: true });

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  await context.addCookies([{ name: 'cp_session', value: session.token, url: base, httpOnly: true }]);
  await context.route('**/*', route => {
    const request = route.request();
    const url = new URL(request.url());
    const invalidDraftValidation = url.pathname === '/api/console/stock/drafts' && request.method() === 'POST';
    return url.origin === base && (invalidDraftValidation || ['GET', 'HEAD'].includes(request.method())) ? route.continue() : route.abort();
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));

  const overviewResponse = await context.request.get(base + '/api/console/stock/email-workspace/overview');
  assert.equal(overviewResponse.status(), 200);
  const overview = await overviewResponse.json();
  assert.equal(overview.counts.incoming, db.prepare("SELECT count(*) count FROM stock_messages WHERE direction='incoming'").get().count);
  assert.equal(overview.counts.outgoing, db.prepare("SELECT count(*) count FROM stock_messages WHERE direction='outgoing'").get().count);
  assert.equal(overview.health.live_send, 'Disabled');
  assert.equal(overview.health.inbound, 'Disabled');
  assert.equal(Object.values(overview.health).some(value => typeof value === 'string' && /re_[A-Za-z0-9]{16,}/.test(value)), false);

  await page.goto(base + '/console/admin/email-operations');
  await page.getByRole('heading', { name: 'Email & RFQ Operations' }).waitFor();
  await page.getByText('Operational status', { exact: true }).waitFor();
  await page.screenshot({ path: output + '/01-overview.png', fullPage: true });

  await page.getByRole('tab', { name: 'Inbox', exact: true }).click();
  await page.getByText(/Page 1 .* messages/).waitFor();
  const inboxResponse = await context.request.get(base + '/api/console/stock/email-workspace/messages?direction=incoming&page=1&page_size=20');
  assert.equal(inboxResponse.status(), 200);
  const inbox = await inboxResponse.json();
  if (inbox.items.length) {
    const detailResponse = await context.request.get(base + `/api/console/stock/email-workspace/messages/${inbox.items[0].id}`);
    assert.equal(detailResponse.status(), 200);
    const detail = await detailResponse.json();
    assert.equal('body_html' in detail, false);
    assert.ok(Array.isArray(detail.audit) && Array.isArray(detail.attachments));
  }
  await page.getByLabel('Search email').fill('definitely-no-email-match');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByText('No messages match these filters.', { exact: true }).waitFor();
  await page.getByLabel('Search email').clear();
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByText(/Page 1 .* messages/).waitFor();
  await page.screenshot({ path: output + '/02-inbox-search.png', fullPage: true });

  await page.getByRole('tab', { name: 'Compose', exact: true }).click();
  await page.getByRole('heading', { name: 'Compose email' }).waitFor();
  await page.getByLabel('To').fill('invalid-address');
  await page.getByLabel('Subject').fill('Validation-only browser acceptance');
  await page.getByLabel('Message body').fill('This content is not saved or sent.');
  await page.getByRole('button', { name: 'Preview', exact: true }).click();
  await page.getByRole('region', { name: 'Email preview' }).waitFor();
  const rejectedDraft = page.waitForResponse(response => response.url() === base + '/api/console/stock/drafts' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click();
  assert.equal((await rejectedDraft).status(), 422);
  await page.locator('p[role="alert"]').filter({ hasText: 'Enter a valid email address' }).waitFor();
  await page.screenshot({ path: output + '/03-compose-validation.png', fullPage: true });

  for (const tab of ['Drafts', 'Outbox', 'Sent']) {
    await page.getByRole('tab', { name: tab, exact: true }).click();
    await page.getByRole('heading', { name: tab === 'Sent' ? 'Sent messages' : tab }).waitFor();
  }
  await page.getByRole('tab', { name: 'Quarantine & Review', exact: true }).click();
  await page.getByRole('heading', { name: 'Quarantine & Security Review' }).waitFor();
  await page.screenshot({ path: output + '/04-quarantine.png', fullPage: true });

  await page.getByRole('tab', { name: 'RFQ Processing', exact: true }).click();
  await page.getByRole('heading', { name: 'RFQ processing queue' }).waitFor();
  await page.getByLabel('Search RFQs').fill('no-rfq-matches-this');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByText('No RFQs match.', { exact: true }).waitFor();
  await page.getByLabel('Search RFQs').clear();
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.screenshot({ path: output + '/05-rfq-queue.png', fullPage: true });

  await page.getByRole('tab', { name: 'Settings & Health', exact: true }).click();
  await page.getByRole('heading', { name: 'Settings & integration health' }).waitFor();
  await page.getByText('Credential values are never returned.', { exact: false }).waitFor();
  await page.screenshot({ path: output + '/06-settings-health.png', fullPage: true });

  const agentRoutes = ['supplier-discovery', 'supplier-qualification', 'supplier-catalog', 'supplier-stock',
    'buyer-discovery', 'buyer-rfq', 'buyer-intent', 'buyer-matching', 'ops-pricing', 'ops-compliance'];
  const routeResults = [];
  for (const id of agentRoutes) {
    const response = await page.goto(base + '/console/admin/agents/' + id);
    assert.equal(response?.status(), 200, id);
    await page.locator('main').waitFor();
    const text = await page.locator('main').innerText();
    const heading = await page.locator('main h1').first().innerText();
    assert.ok(heading.trim().length > 3, `${id} did not render a dashboard heading`);
    assert.doesNotMatch(text, /Application error|Internal Server Error/i);
    routeResults.push({ id, status: response?.status(), heading });
  }

  await page.goto(base + '/console/admin/email-operations');
  await page.getByRole('heading', { name: 'Email & RFQ Operations' }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await page.screenshot({ path: output + '/07-mobile.png', fullPage: true });

  const overviewPattern = '**/api/console/stock/email-workspace/overview';
  await page.route(overviewPattern, route => route.fulfill({ status: 503, json: { detail: 'Controlled email workspace outage' } }));
  await page.reload();
  await page.getByRole('alert').getByText('Controlled email workspace outage').waitFor();
  await page.unroute(overviewPattern);
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await page.getByText('Operational status', { exact: true }).waitFor();

  assert.deepEqual({
    messages: db.prepare('SELECT count(*) count FROM stock_messages').get().count,
    drafts: db.prepare('SELECT count(*) count FROM email_drafts').get().count,
    approvals: db.prepare('SELECT count(*) count FROM email_approvals').get().count,
    rfqs: db.prepare('SELECT count(*) count FROM buyer_rfqs').get().count,
  }, original);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ overview: overview.counts, health: overview.health, routes: routeResults, canonicalCounts: original }, null, 2));
  console.log('Authenticated Email/RFQ and ten-agent browser checks passed.');
} finally {
  await browser.close();
  db.close();
}
