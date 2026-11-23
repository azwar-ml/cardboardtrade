import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import Database from 'better-sqlite3';
import {chromium} from 'playwright';
const normal=process.env.WALKTHROUGH_NORMAL==='1',base=normal?'http://localhost:3000':'http://localhost:3030',backend=normal?'http://127.0.0.1:8000':'http://127.0.0.1:8030';
const directory=path.resolve(normal?'data':'.qa-supplier-walkthrough-20261119'),out=path.resolve('../deliverables/supplier-live-walkthrough');
const db=new Database(path.join(directory,'trade.db'),{readonly:true});
const session=db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());assert.ok(session);
const browser=await chromium.launch({headless:process.env.WALKTHROUGH_VISIBLE!=='1'}),context=await browser.newContext({viewport:{width:1440,height:1000}});
await context.addCookies([{name:'cp_session',value:session.token,url:base,httpOnly:true,sameSite:'Lax'}]);
const page=await context.newPage(),report={environment:normal?'Normal application — read-only':'Restarted disposable QA copy',checks:[],errors:[],external_requests:[]};
page.on('pageerror',e=>report.errors.push(e.message));context.on('request',r=>{if(!['localhost','127.0.0.1'].includes(new URL(r.url()).hostname))report.external_requests.push(r.url());});
async function check(name,fn){try{await fn();report.checks.push({name,status:'PASS'});console.log('PASS',name);}catch(e){report.checks.push({name,status:'FAIL',error:e.stack});await page.screenshot({path:path.join(out,(normal?'normal':'restart')+'-failure.png'),fullPage:true});throw e;}}
const get=async p=>{const r=await context.request.get(base+'/api/console/'+p);assert.equal(r.status(),200,await r.text());return r.json();};
try{
 await check('Correct backend and shared intended database; anonymous APIs denied',async()=>{
  const health=await(await context.request.get(backend+'/health')).json();assert.equal(health.database_fingerprint,createHash('sha256').update(path.join(directory,'trade.db').replaceAll('\\','/').toLowerCase()).digest('hex'));report.backend=health;
  const anon=await browser.newContext();for(const route of ['discovery','qualification','catalog','stock'])assert.equal((await anon.request.get(base+'/api/console/'+route+'/summary')).status(),401);await anon.close();
 });
 await check('All four actual Admin dashboards, controls, category cards and honest statuses',async()=>{
  await page.goto(base+'/console/admin/agents');await page.getByRole('heading',{name:'AI Control Center',exact:true}).waitFor();
  for(const id of ['supplier-discovery','supplier-qualification','supplier-catalog','supplier-stock'])assert.equal(await page.locator(`[data-agent-id="${id}"]`).count(),1);
  for(const [id,title,control] of [['supplier-discovery','Supplier Discovery','Run Now'],['supplier-qualification','Supplier Verification & Market Prices',null],['supplier-catalog','Supplier Catalog Intake',null],['supplier-stock','Supplier Stock Monitor','Run monitoring cycle']]){
   await page.goto(base+'/console/admin/agents');await page.locator(`[data-agent-id="${id}"]`).click();await page.getByRole('heading',{name:title,exact:true}).waitFor();
   assert.equal(await page.getByRole('heading',{name:'Dashboard preview',exact:true}).count(),0);if(control)await page.getByRole('button',{name:control,exact:true}).waitFor();
   if(id==='supplier-catalog')for(const t of ['Overview','Catalog Imports','Product Review','Supplier Catalog']){await page.getByRole('tab',{name:t,exact:true}).click();await page.getByRole('tabpanel',{name:t,exact:true}).waitFor();}
   if(id==='supplier-stock')for(const t of ['Overview','Suppliers','Stock Requests','Supplier Inbox','Inventory Changes','Follow-Ups','Agent Activity','Settings']){await page.getByRole('tab',{name:t,exact:true}).click();await page.getByRole('tabpanel',{name:t,exact:true}).waitFor();}
   if(id==='supplier-qualification')for(const t of ['Market Prices','Supplier Verification']){await page.getByRole('tab',{name:t,exact:true}).click();await page.getByRole('tabpanel',{name:t,exact:true}).waitFor();}
   assert.match(await page.locator('main h1').evaluate(e=>getComputedStyle(e).fontFamily),/inter/i);await page.screenshot({path:path.join(out,`${normal?'normal':'restart'}-${id}.png`),fullPage:true});
  }
  const stock=await get('stock/summary');assert.equal(stock.email.mode,'mock');assert.equal(stock.email.live_ready,false);assert.equal(stock.settings.automatic_drafts,false);if(normal){assert.equal(stock.email.inbound_enabled,false);const schedule=(await get('discovery/summary')).schedule;assert.equal(schedule.enabled,true);assert.equal(schedule.interval_seconds,172800);report.schedule=schedule;}
 });
 if(!normal)await check('Restart retains linked supplier, evidence, approvals, attachments, AI validation and synchronized inventory',async()=>{
  const identity=JSON.parse(fs.readFileSync(path.join(out,'handoff-identity.json')));
  const lead=await get('discovery/leads/'+identity.lead_id),job=await get('qualification/jobs/'+identity.qualification_job_id);assert.equal(lead.linked_vendor_id,32);assert.equal(job.review_status,'Reviewed');assert.equal(job.report.ai.status,'Available');assert.ok(job.report.evidence.every(e=>e.url&&e.observed_at));
  const catalog=(await get('catalog/products')).products;report.catalog_response_keys=Object.keys(await get('catalog/products'));
  const inventory=(await get('stock/inventory')).rows.find(r=>r.ref==='QA-BOARD-1');assert.equal(inventory.vendor_id,32);assert.equal(String(inventory.data.quantity),'100');assert.equal(inventory.data.price,'50');
  assert.equal(db.prepare("SELECT count(*) n FROM stock_proposals WHERE status='Approved'").get().n,1);assert.equal(db.prepare("SELECT count(*) n FROM stock_proposals WHERE status='Rejected'").get().n,1);assert.equal(db.prepare("SELECT count(*) n FROM stock_ai_usage WHERE status='Validated'").get().n,1);assert.equal(db.prepare('SELECT count(*) n FROM stock_attachments').get().n,1);assert.equal(db.prepare("SELECT count(*) n FROM stock_messages WHERE status='Mock Sent'").get().n,1);assert.equal(db.pragma('integrity_check',{simple:true}),'ok');assert.equal(db.pragma('foreign_key_check').length,0);report.inventory=inventory;void catalog;
  await page.goto(base+'/console/inventory?view=catalog');await page.getByText(/Supplier-reported qty: 100 piece/).waitFor();await page.screenshot({path:path.join(out,'restart-synchronized-inventory.png'),fullPage:true});
 });
 await check('Desktop and mobile supplier dashboards remain readable without horizontal page overflow',async()=>{
  for(const width of [1440,390]){await page.setViewportSize({width,height:844});for(const id of ['supplier-discovery','supplier-qualification','supplier-catalog','supplier-stock']){await page.goto(base+'/console/admin/agents/'+id);await page.locator('main h1').waitFor();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await page.screenshot({path:path.join(out,`${normal?'normal':'restart'}-${id}-${width}.png`)});}}
 });
 assert.equal(report.errors.length,0);assert.equal(report.external_requests.length,0);
}finally{db.close();fs.writeFileSync(path.join(out,normal?'normal-browser.json':'persistence-browser.json'),JSON.stringify(report,null,2));await context.close();await browser.close();}
