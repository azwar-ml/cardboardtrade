import {chromium,expect} from 'playwright/test';
import Database from 'better-sqlite3';
import fs from 'node:fs';
const db=new Database('data/trade.db',{readonly:true});
const row=db.prepare("SELECT s.token FROM sessions s JOIN users u ON s.user_id=u.id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());if(!row)throw new Error('Existing Admin session required');
const supplier=db.prepare('SELECT * FROM discovery_schedule').all(),buyer=db.prepare('SELECT * FROM buyer_discovery_schedule').all();
const browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});await context.addCookies([{name:'cp_session',value:row.token,url:'http://localhost:3000'}]);
await context.route('**/*',r=>['GET','HEAD'].includes(r.request().method())&&['localhost','127.0.0.1'].includes(new URL(r.request().url()).hostname)?r.continue():r.abort());
const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
try{
 await page.goto('http://localhost:3000/console/admin/agents/buyer-rfq');
 for(const t of ['Overview','RFQ Inbox','Upload & Processing','Extraction Review','Clarifications','Lifecycle History','Settings'])await page.getByRole('button',{name:t,exact:true}).click();
 const summary=await context.request.get('http://localhost:3000/api/console/buyer-rfq/summary');expect(summary.status()).toBe(200);const data=await summary.json();expect(data.counts.total).toBe(db.prepare('SELECT count(*) n FROM buyer_rfqs').get().n);
 await page.getByRole('button',{name:'Overview',exact:true}).click();await page.screenshot({path:'../deliverables/buyer-agents/rfq-normal-overview.png',fullPage:true});
 await page.getByRole('link',{name:'← All agents',exact:true}).click();await expect(page.getByRole('tab',{name:'Buyer (4)',exact:true})).toHaveAttribute('aria-selected','true');
 expect(db.prepare('SELECT * FROM discovery_schedule').all()).toEqual(supplier);expect(db.prepare('SELECT * FROM buyer_discovery_schedule').all()).toEqual(buyer);expect(errors).toEqual([]);
 fs.writeFileSync('../deliverables/buyer-agents/rfq-normal-browser.json',JSON.stringify({summary:data,supplier_schedule_unchanged:true,buyer_schedule_unchanged:true,errors,mutations:0},null,2));console.log('PASS normal RFQ sections, counts, Buyer Back and schedule preservation');
}finally{db.close();await browser.close();}
