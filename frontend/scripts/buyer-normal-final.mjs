// Read-only browser verification using the user's existing normal Admin session.
import {chromium,expect} from 'playwright/test';
import Database from 'better-sqlite3';
import fs from 'node:fs';
const db=new Database('data/trade.db',{readonly:true});
const session=db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());
if(!session)throw new Error('No existing normal Admin session');
const before=db.prepare('SELECT * FROM discovery_schedule').all();
const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1440,height:1000}});
await context.addCookies([{name:'cp_session',value:session.token,url:'http://localhost:3000'}]);
const errors=[],blocked=[];
await context.route('**/*',async route=>{
 const r=route.request(),u=new URL(r.url());
 if(!['localhost','127.0.0.1'].includes(u.hostname)||!['GET','HEAD'].includes(r.method())){blocked.push({method:r.method(),host:u.hostname});return route.abort();}
 return route.continue();
});
const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
const base='http://localhost:3000/console/admin/agents/buyer-discovery';
const out='../deliverables/buyer-agents';
const checks=[];
try{
 await page.goto(base);
 await page.getByText('Shared search budget: 8 / 20',{exact:false}).waitFor();
 for(const name of ['Overview','Buyer Leads','Research Jobs','Review Queue','Search Configuration','Activity & History','Settings']){
  await page.getByRole('button',{name,exact:true}).click();
  if(name==='Research Jobs'){
   await page.getByRole('button',{name:/Job #1 · Failed/}).click();
   await page.getByText('Cannot establish robots permission',{exact:false}).waitFor();
   await page.screenshot({path:out+'/normal-final-job.png',fullPage:true});
  }
  if(name==='Settings'||name==='Search Configuration'){
   await expect(page.getByLabel('city',{exact:true})).toHaveValue('Lahore');
   await expect(page.getByRole('button',{name:'Run Now',exact:true})).toBeDisabled();
  }
  checks.push(name+' PASS');
 }
 await page.getByRole('button',{name:'Overview',exact:true}).click();
 const summary=await context.request.get('http://localhost:3000/api/console/buyer-discovery/summary');
 expect(summary.status()).toBe(200);
 const data=await summary.json();expect(data.total).toBe(0);expect(data.jobs).toBe(1);expect(data.provider.usage.used).toBe(8);expect(data.provider.usage.limit).toBe(20);expect(data.schedule.enabled).toBe(0);
 await page.screenshot({path:out+'/normal-final-overview.png',fullPage:true});
 await page.getByRole('link',{name:'← All agents',exact:true}).click();
 await expect(page.getByRole('tab',{name:'Buyer (4)',exact:true})).toHaveAttribute('aria-selected','true');
 expect(await page.locator('[data-testid="agent-card"]').count()).toBe(4);
 await page.locator('[data-agent-id="buyer-discovery"]').click();await page.waitForURL(base);await page.reload();
 await page.getByText('Shared search budget: 8 / 20',{exact:false}).waitFor();
 await page.setViewportSize({width:400,height:850});
 await page.screenshot({path:out+'/normal-final-mobile.png',fullPage:true});
 expect(db.prepare('SELECT * FROM discovery_schedule').all()).toEqual(before);
 expect(errors).toEqual([]);expect(blocked).toEqual([]);
 fs.writeFileSync(out+'/normal-final-browser.json',JSON.stringify({checks,summary:data,supplier_schedule_unchanged:true,buyer_schedule:db.prepare('SELECT * FROM buyer_discovery_schedule').all(),errors,blocked,read_only:true},null,2));
 console.log('PASS all seven sections, job 1, 8/20 usage, zero leads, disabled research, Buyer Back, refresh, supplier schedule unchanged; no writes/external requests');
}finally{db.close();await browser.close();}
