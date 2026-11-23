import { chromium } from 'playwright';
import Database from 'better-sqlite3';
import fs from 'node:fs';
import assert from 'node:assert/strict';

const db = new Database('data/trade.db', {readonly:true,fileMustExist:true});
const session = db.prepare("SELECT token FROM sessions JOIN users ON users.id=sessions.user_id WHERE role='admin' AND active=1 AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());
if (!session) throw new Error('An active local Admin session is required');
const browser = await chromium.launch();
const base = 'http://localhost:3000';
const baseline = process.argv.includes('--baseline');
const legacy = process.argv.includes('--legacy');
const output = '../deliverables/deployment/' + (baseline ? 'browser-baseline' : 'browser');
fs.mkdirSync(output,{recursive:true});
const report = [];
try {
 const context = await browser.newContext({viewport:{width:1440,height:960}});
 await context.addCookies([{name:'cp_session',value:session.token,url:base,httpOnly:true}]);
 await context.route('**/*', route => {
  const request = route.request();
  const url = new URL(request.url());
  const pricingForm = legacy && request.method()==='POST' && url.origin===base && url.pathname==='/console/admin/pricing';
  return (pricingForm || ['GET','HEAD','OPTIONS'].includes(request.method())) && ['localhost','127.0.0.1'].includes(url.hostname) ? route.continue() : route.abort();
 });
 const agents = {'supplier-discovery':'discovery/summary','supplier-qualification':'qualification/summary','supplier-catalog':'catalog/summary','supplier-stock':'stock/summary','buyer-discovery':'buyer-discovery/summary','buyer-rfq':'buyer-rfq/summary','buyer-intent':'buyer-intent/summary','buyer-matching':'buyer-matching/summary','email-operations':'stock/email-overview'};
 if (!baseline) Object.assign(agents, {'ops-pricing':'operations/pricing/summary','ops-compliance':'operations/compliance/summary'});
 const count = table => db.prepare('SELECT count(*) n FROM '+table).get().n;
 if (!baseline) {
  const anonymous = await browser.newContext();
  try {
   for (const api of Object.values(agents)) {
    assert.equal((await anonymous.request.get(base+'/api/console/'+api)).status(),401,api);
   }
   const approval = '/api/console/stock/drafts/-1/approvals';
   const authorization = '/api/console/operations/pricing/evaluations/-1/authorize';
   const request = {data:{action:'send',approval_id:1,revision:1,confirmation:'SEND LIVE'}};
   assert.equal((await anonymous.request.post(base+approval,request)).status(),401);
   assert.equal((await anonymous.request.post(base+authorization)).status(),401);
   assert.equal((await context.request.post(base+approval,request)).status(),404);
   assert.equal((await context.request.post(base+authorization)).status(),404);
  } finally {
   await anonymous.close();
  }
  const center = await context.newPage();
  await center.goto(base+'/console/admin/agents?category=operations');
  for (const [name, expected] of [['Operations',2],['Supplier',4],['Buyer',4]]) {
   await center.getByRole('tab',{name:`${name} (${expected})`}).click();
   assert.equal(await center.getByTestId('agent-card').count(),expected);
   for (const card of await center.getByTestId('agent-card').all()) {
    const id = await card.getAttribute('data-agent-id');
    assert.ok(Object.hasOwn(agents,id));
    assert.equal(await card.getAttribute('href'),'/console/admin/agents/'+id);
   }
   assert.equal(await center.getByRole('heading',{name:'Workflow Monitor',exact:true}).count(),0);
   await center.getByText('Checking backend',{exact:true}).first().waitFor({state:'hidden'});
   assert.equal(await center.getByText('Backend summary unavailable',{exact:true}).count(),0);
   if (name === 'Operations') {
    for (const agent of ['pricing','compliance']) {
     const response = await context.request.get(base+'/api/console/operations/'+agent+'/summary');
     assert.equal(response.status(),200);
     const {status} = await response.json();
     await center.locator(`[data-agent-id="ops-${agent}"]`).getByText(status,{exact:true}).waitFor();
    }
   }
   await center.screenshot({path:`${output}/control-center-${name.toLowerCase()}.png`});
  }
  await center.close();
 }
 if (legacy) {
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(base+'/console/admin/pricing');
  const fields = ['fx_pkr_per_usd','margin_pct','fob_usd_per_cbm','min_margin_usd_per_pc'];
  const lookup = db.prepare('SELECT value FROM settings WHERE key=?');
  const snapshot = fields.map(field=>lookup.get(field).value);
  for (const [index,field] of fields.entries()) {
   assert.equal(Number(await page.locator(`input[name="${field}"]`).inputValue()),Number(snapshot[index]));
  }
  await page.locator('input[name="fx_pkr_per_usd"]').fill('0');
  await page.getByRole('button',{name:'Save settings'}).click();
  await page.getByText('Check the submitted fields and try again.',{exact:true}).waitFor();
  for (const [index,field] of fields.entries()) {
   await page.locator(`input[name="${field}"]`).fill(snapshot[index]);
  }
  await page.getByRole('button',{name:'Save settings'}).click();
  await page.getByText('Pricing and freight settings saved.',{exact:true}).waitFor();
  await page.goto(base+'/console/admin/pricing');
  const laneFields = db.prepare('SELECT code,rate_40hc_usd,transit_days,active FROM freight_lanes').all();
  const originFields = db.prepare('SELECT city,inland_usd_per_cbm FROM origins').all();
  for (const lane of laneFields) {
   assert.equal(Number(await page.locator(`input[name="rate:${lane.code}"]`).inputValue()),lane.rate_40hc_usd);
   assert.equal(Number(await page.locator(`input[name="transit:${lane.code}"]`).inputValue()),lane.transit_days);
   assert.equal(await page.locator(`input[name="active"][value="${lane.code}"]`).isChecked(),Boolean(lane.active));
  }
  for (const origin of originFields) {
   assert.equal(Number(await page.locator(`input[name="inland:${origin.city}"]`).inputValue()),origin.inland_usd_per_cbm);
  }
  await page.getByRole('button',{name:'Save freight rates'}).click();
  await page.getByText('Pricing and freight settings saved.',{exact:true}).waitFor();
  await page.reload();
  assert.deepEqual(fields.map(field=>lookup.get(field).value),snapshot);
  assert.deepEqual(db.prepare('SELECT code,rate_40hc_usd,transit_days,active FROM freight_lanes').all(),laneFields);
  assert.deepEqual(db.prepare('SELECT city,inland_usd_per_cbm FROM origins').all(),originFields);
  await page.screenshot({path:output+'/legacy-pricing.png'});
  for (const [table,path] of [['vendors','vendors'],['buyers','buyers'],['uploads','uploads']]) {
   const row = db.prepare('SELECT id FROM '+table+' ORDER BY id LIMIT 1').get();
   if (!row) continue;
   await page.goto(base+'/console/'+path+'/'+row.id);
   await page.locator('main h1').first().waitFor();
  }
  await page.goto(base+'/console/admin/users');
  await page.getByRole('heading',{name:'Users',exact:true}).waitFor();
  assert.deepEqual(errors,[]);
  fs.writeFileSync(output+'/legacy-results.json',JSON.stringify({pricingValidation:'Passed',pricingNoOp:'Passed',freightNoOp:'Passed',
    canonicalSettingsUnchanged:true,vendorBuyerUploadAndAccountForms:'Loaded',errors},null,2));
  await page.close();
 }
 for (const [id, api] of Object.entries(agents)) {
  const page = await context.newPage();
  const entry = {id, errors:[]};
  page.on('pageerror', error => entry.errors.push(error.message));
  page.on('response', response => {if(response.status()>=400) entry.errors.push(response.status()+' '+new URL(response.url()).pathname);});
  const route = id==='email-operations'?'/console/admin/email-operations':'/console/admin/agents/'+id;
  try {
   await page.goto(base+route,{timeout:20000});
   entry.heading = await page.locator('main h1').first().innerText({timeout:7000});
   const response = await context.request.get(base+'/api/console/'+api);
   entry.apiStatus = response.status();
   assert.equal(entry.apiStatus, 200);
   const data = await response.json();
   if (id === 'supplier-catalog') assert.equal(data.extracted,count('catalog_rows'));
   if (id === 'buyer-discovery') assert.equal(data.total,count('buyer_discovery_leads'));
   if (id === 'buyer-rfq') assert.equal(data.counts.total,count('buyer_rfqs'));
   if (id === 'buyer-matching') {
    assert.equal(data.inventory.excluded_legacy_items,count('items'));
    if (!count('catalog_products')) assert.equal(data.inventory.code,'NO_VERIFIED_INVENTORY');
   }
   if (id.startsWith('ops-')) {
    await page.getByText(data.status, {exact:true}).waitFor();
    assert.equal(data.evaluations, db.prepare('SELECT count(*) n FROM ops_evaluations WHERE agent=?').get(id.slice(4)).n);
   }
   const tabs = id === 'buyer-rfq'
    ? ['Overview','RFQ Inbox','Upload & Processing','Extraction Review','Clarifications','Lifecycle History','Settings'].map(label => page.getByRole('button',{name:label,exact:true}))
    : await page.getByRole('tab').all();
   entry.tabs = [];
   for (const tab of tabs) {
    const label = await tab.innerText({timeout:3000});
    await tab.click({timeout:3000});
    if (id.startsWith('ops-')) await page.getByRole('tabpanel',{name:label,exact:true}).waitFor();
    if (id === 'buyer-discovery' && label === 'Buyer Leads') {
     for (const company of ['Innovative Biscuits','Mayfair Pakistan / Asian Food Industries Limited']) {
      await page.getByText(company,{exact:true}).first().waitFor();
     }
    }
    if (id === 'ops-pricing' && label === 'Quote Evaluations') {
     const offer = page.getByLabel('Catalog offer ID',{exact:true});
     assert.ok(await offer.evaluate(input => input.validity.valueMissing));
     if (!baseline) {
      await page.getByRole('button',{name:'Add allocation'}).click();
      assert.equal(await page.getByLabel('Catalog offer ID',{exact:true}).count(),2);
      assert.ok(await page.getByLabel('Approved sourcing shortlist ID',{exact:true}).evaluate(input => input.validity.valueMissing));
      await page.getByRole('button',{name:'Remove last allocation'}).click();
     }
    }
    if (!baseline && id === 'ops-compliance' && label === 'Settings') {
     const rule = page.getByLabel(/^Outbound email/);
     await rule.selectOption('Needs Review');
     assert.equal(await rule.inputValue(),'Needs Review');
    }
    if (!baseline && id === 'ops-pricing' && label === 'Pricing Exceptions') {
     const outcome = page.getByLabel(/^Outcome/);
     await outcome.selectOption('Block');
     assert.equal(await outcome.inputValue(),'Block');
    }
    entry.tabs.push(label);
   }
   if (id === 'email-operations') {
    await page.getByRole('heading',{name:'Quarantine & Review'}).waitFor();
    if (!baseline) await page.getByRole('heading',{name:'Outbound controls'}).waitFor();
    assert.equal(data.counts.quarantined,db.prepare("SELECT count(*) n FROM stock_messages WHERE status='Quarantined'").get().n);
    if (!baseline && count('email_drafts')) {
     await page.getByRole('button',{name:'Drafts',exact:true}).click();
     await page.getByRole('button',{name:'Open draft',exact:true}).first().click();
     await page.getByLabel('Pricing evaluation ID for commercial quotes').waitFor();
     await page.getByRole('button',{name:'View Revisions',exact:true}).click();
     await page.getByRole('button',{name:'View Approval History',exact:true}).click();
     await page.getByRole('button',{name:'Outbox',exact:true}).click();
     entry.tabs.push('Draft review', 'Revision history', 'Approval history', 'Outbox');
     await page.getByRole('link',{name:'Open Supplier Stock Monitor',exact:true}).click();
     await page.getByRole('heading',{name:'Supplier Stock Monitor',exact:true}).waitFor();
     await page.goBack();
     await page.getByRole('heading',{name:'Email Operations',exact:true}).waitFor();
    }
   }
   await page.reload({timeout:20000});
   await page.locator('main h1').first().waitFor();
   await page.screenshot({path:output+'/'+id+'-desktop.png'});
   await page.setViewportSize({width:390,height:844});
   await page.screenshot({path:output+'/'+id+'-mobile.png'});
   entry.mobileOverflow = await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
  } catch (error) { entry.error = error.message; }
  await page.close();
  report.push(entry);
  fs.writeFileSync(output+'/results.json',JSON.stringify(report,null,2));
 }
 assert.ok(report.every(entry => entry.apiStatus === 200 && !entry.error && !entry.mobileOverflow && !entry.errors.length), 'One or more dashboard checks failed');
} finally { db.close(); await browser.close(); }
