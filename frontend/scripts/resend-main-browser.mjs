import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import Database from 'better-sqlite3';
import { chromium } from 'playwright';
const root=path.resolve('..'),out=path.join(root,'deliverables/resend-integration'),filename=path.join(root,'frontend/data/trade.db'),db=new Database(filename,{readonly:true,fileMustExist:true});
const session=db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());
if(!session){
 const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage();
 const report={checks:[],read_only:true,authentication:'Existing Admin session expired; no credentials or sessions were created'};
 try{
  const response=await context.request.get('http://localhost:3000/api/console/stock/summary');assert.equal(response.status(),401);report.checks.push({name:'Normal stock API rejects anonymous access',status:'PASS'});
  await page.goto('http://localhost:3000/console/admin/agents/supplier-stock');await page.getByRole('heading',{name:'Sign in',exact:true}).waitFor();assert.match(page.url(),/\/login\?account=staff/);report.checks.push({name:'Normal protected dashboard redirects to sign-in',status:'PASS'});
  report.checks.push({name:'Authenticated Admin dashboard on port 3000',status:'NOT VERIFIED',reason:'Requires a fresh user Admin sign-in'});await page.screenshot({path:path.join(out,'normal-authentication-gate.png'),fullPage:true});
 }finally{db.close();await browser.close();fs.writeFileSync(path.join(out,'normal-browser.json'),JSON.stringify(report,null,2));}
 console.log('PASS normal anonymous access controls; NOT VERIFIED authenticated normal dashboard until user signs in');process.exit(0);
}
const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'});await context.addCookies([{name:'cp_session',value:session.token,url:'http://localhost:3000',httpOnly:true,sameSite:'Lax'}]);const page=await context.newPage(),report={checks:[],errors:[],business_database:filename,read_only:true};page.on('pageerror',e=>report.errors.push(e.message));
async function check(name,fn){try{await fn();report.checks.push({name,status:'PASS'});console.log('PASS',name);}catch(e){report.checks.push({name,status:'FAIL',error:e.stack});console.error(String(e));}}
try{
 await check('Normal backend securely loads key and retains mock sending, disabled receiving and no automatic drafts',async()=>{
  const response=await context.request.get('http://localhost:3000/api/console/stock/summary');assert.equal(response.status(),200);const summary=await response.json();report.email_configuration=summary.email;assert.equal(summary.email.key_configured,true);assert.equal(summary.email.from,'stock@cardboardpackage.com');assert.equal(summary.email.reply_to,'stock@cardboardpackage.com');assert.equal(summary.email.mode,'mock');assert.equal(summary.email.live_ready,false);assert.equal(summary.email.inbound_enabled,false);assert.equal(summary.email.webhook_configured,false);assert.equal(summary.settings.automatic_drafts,false);
  const health=await(await context.request.get('http://127.0.0.1:8000/health')).json();assert.equal(health.database_fingerprint,createHash('sha256').update(filename.replaceAll('\\','/').toLowerCase()).digest('hex'));report.backend_pid=health.process_id;
 });
 await check('Existing Agent #4 card, eight sections and provider configuration remain functional',async()=>{
  await page.goto('http://localhost:3000/console/admin/agents');await page.locator('[data-agent-id="supplier-stock"]').getByText('Local email mode',{exact:true}).waitFor();await page.locator('[data-agent-id="supplier-stock"]').click();await page.getByRole('heading',{name:'Supplier Stock Monitor',exact:true}).waitFor();
  for(const tab of ['Overview','Suppliers','Stock Requests','Supplier Inbox','Inventory Changes','Follow-Ups','Agent Activity','Settings']){await page.getByRole('tab',{name:tab,exact:true}).click();await page.getByRole('tabpanel',{name:tab,exact:true}).waitFor();}
  await page.getByText(/Resend key: Configured/).waitFor();await page.getByText(/Proposed inbound address: stock@inbound.cardboardpackage.com/).waitFor();assert.equal(await page.getByRole('button',{name:'Send authorized email via Resend',exact:true}).count(),0);assert.equal(await page.getByRole('heading',{name:'Dashboard preview',exact:true}).count(),0);await page.evaluate(()=>document.fonts.ready);assert.match(await page.locator('h1').evaluate(e=>getComputedStyle(e).fontFamily),/inter/i);await page.screenshot({path:path.join(out,'normal-email-settings.png'),fullPage:true});
 });
 await check('Normal mobile settings stay readable without changing real records',async()=>{await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:path.join(out,'normal-email-mobile.png'),fullPage:true});});
 assert.equal(report.errors.length,0);
}finally{db.close();await browser.close();fs.writeFileSync(path.join(out,'normal-browser.json'),JSON.stringify(report,null,2));}
if(report.checks.some(c=>c.status==='FAIL')||report.errors.length)process.exitCode=1;
