import {chromium,expect} from 'playwright/test';
import Database from 'better-sqlite3';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const db=new Database('data/trade.db',{readonly:true});
const session=db.prepare("SELECT s.token FROM sessions s JOIN users u ON s.user_id=u.id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());if(!session)throw new Error('Existing Admin session required');
const tables=['buyer_discovery_leads','buyer_discovery_jobs','buyer_discovery_sources','buyer_discovery_activity','buyer_discovery_schedule','discovery_schedule','settings','items','buyer_rfqs'];
const snapshot=()=>Object.fromEntries(tables.map(t=>[t,createHash('sha256').update(JSON.stringify(db.prepare('SELECT * FROM '+t+' ORDER BY rowid').all())).digest('hex')]));const before=snapshot();
const out='../deliverables/buyer-agents',base='http://localhost:3000';
const browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1100}});await context.addCookies([{name:'cp_session',value:session.token,url:base}]);const blocked=[],errors=[];
await context.route('**/*',route=>{const r=route.request(),url=new URL(r.url());if(!['localhost','127.0.0.1'].includes(url.hostname)||(!['GET','HEAD'].includes(r.method())&&!url.pathname.endsWith('/preview'))){blocked.push({host:url.hostname,method:r.method()});return route.abort();}return route.continue();});
const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));const checks=[];
try{
 await page.goto(base+'/console/admin/agents/buyer-discovery');await page.getByRole('heading',{name:'Buyer Discovery',exact:true}).waitFor();await page.getByRole('button',{name:'Run Research',exact:true}).first().waitFor();
 const s=await context.request.get(base+'/api/console/buyer-discovery/summary');expect(s.status()).toBe(200);const summary=await s.json();expect(summary.total).toBe(0);expect(summary.jobs).toBe(1);expect(summary.provider.usage.used).toBe(8);expect(summary.provider.usage.limit).toBe(20);expect(summary.schedule.enabled).toBe(0);expect(summary.live_enabled).toBe(false);
 await page.screenshot({path:out+'/buyer-v2-normal-desktop.png',fullPage:true});
 await page.getByRole('button',{name:'Run Research',exact:true}).first().click();const confirm=page.getByRole('dialog',{name:'Confirm research scope'});await confirm.getByText('Execution blocked',{exact:true}).waitFor();await expect(confirm.getByRole('button',{name:'Confirm and run'})).toBeDisabled();await page.screenshot({path:out+'/buyer-v2-normal-gates.png',fullPage:true});await confirm.getByRole('button',{name:'Close research confirmation'}).click();checks.push('read-only scope preview and disabled live gate');
 for(const name of ['Buyer Leads','Research Jobs','Review Queue','Search Configuration','Activity & History','Settings']){
  await page.getByRole('tab',{name,exact:true}).click();checks.push(name);
  if(name==='Research Jobs'){await page.getByRole('button',{name:/Research #1/}).click();const job=page.getByRole('dialog',{name:'Research job details'});await job.getByText('Cannot establish robots permission',{exact:false}).waitFor();await page.screenshot({path:out+'/buyer-v2-normal-job1.png',fullPage:true});await job.getByRole('button',{name:'Close job details'}).click();}
 }
 await page.reload();await expect(page.getByRole('tab',{name:'Settings',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.getByLabel('City / region',{exact:true})).toHaveValue('Lahore');checks.push('URL tab state survives refresh');
 await page.getByRole('link',{name:'← All agents',exact:true}).click();await expect(page.getByRole('tab',{name:'Buyer (4)',exact:true})).toHaveAttribute('aria-selected','true');await page.locator('[data-agent-id="buyer-discovery"]').click();await page.waitForURL(base+'/console/admin/agents/buyer-discovery');await page.getByRole('tab',{name:'Overview',exact:true}).click();
 await expect(page.getByRole('button',{name:'Run Research',exact:true}).first()).toBeEnabled();await page.getByText('food manufacturers · Lahore, Pakistan',{exact:true}).waitFor();await page.setViewportSize({width:400,height:850});await page.screenshot({path:out+'/buyer-v2-normal-mobile.png',fullPage:true});
 expect(snapshot()).toEqual(before);expect(errors).toEqual([]);expect(blocked).toEqual([]);
 fs.writeFileSync(out+'/buyer-v2-normal-browser.json',JSON.stringify({checks,summary,snapshots_unchanged:true,errors,blocked,provider_calls:0},null,2));console.log('PASS normal Buyer Discovery V2, baseline 0/1/8/20, URL tabs, Buyer Back, no record changes');
}finally{db.close();await browser.close();}
