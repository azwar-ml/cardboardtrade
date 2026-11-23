import {chromium,expect} from 'playwright/test';
import Database from 'better-sqlite3';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const db=new Database('data/trade.db',{readonly:true}),dir='../deliverables/buyer-agents/';
const protectedTables=['buyers','enquiries','buyer_rfqs','buyer_discovery_leads','buyer_discovery_jobs','buyer_discovery_schedule','discovery_schedule','settings','items'];
const snapshots=()=>Object.fromEntries(protectedTables.map(t=>[t,createHash('sha256').update(JSON.stringify(db.prepare('SELECT * FROM '+t+' ORDER BY rowid').all())).digest('hex')]));
if(process.argv.includes('--snapshot')){fs.writeFileSync(dir+'intent-normal-before.json',JSON.stringify(snapshots(),null,2));console.log('Saved read-only business baseline hashes');db.close();process.exit(0);}
const before=JSON.parse(fs.readFileSync(dir+'intent-normal-before.json','utf8'));
const row=db.prepare("SELECT s.token FROM sessions s JOIN users u ON s.user_id=u.id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());if(!row)throw new Error('Existing Admin session unavailable');
const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:1440,height:1000}});
await context.addCookies([{name:'cp_session',value:row.token,url:'http://localhost:3000'}]);
const blocked=[],errors=[];await context.route('**/*',r=>{if(['GET','HEAD'].includes(r.request().method())&&['localhost','127.0.0.1'].includes(new URL(r.request().url()).hostname))return r.continue();blocked.push(r.request().method()+' '+new URL(r.request().url()).pathname);return r.abort();});
const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
try{
 await page.goto('http://localhost:3000/console/admin/agents/buyer-intent');await expect(page.getByRole('heading',{name:'Buyer Intent Signals',exact:true})).toBeVisible();
 for(const tab of ['Overview','Buyer Signals','Opportunities','Requirement Changes','Follow-Up Queue','Activity History','Settings']){await page.getByRole('tab',{name:tab,exact:true}).click();await expect(page.getByRole('tab',{name:tab,exact:true})).toHaveAttribute('aria-selected','true');}
 await expect(page.getByLabel('Enable bounded local source-version reconciliation',{exact:false})).not.toBeChecked();
 const summary=await (await context.request.get('http://localhost:3000/api/console/buyer-intent/summary')).json();expect(summary.total_processed).toBe(db.prepare('SELECT count(*) n FROM buyer_intent_assessments').get().n);expect(summary.total_processed).toBe(0);expect(summary.eligible_sources).toBe(0);expect(summary.provider.authorized).toBe(false);
 const discovery=await (await context.request.get('http://localhost:3000/api/console/buyer-discovery/summary')).json();expect(discovery.total).toBe(0);expect(discovery.jobs).toBe(1);expect(discovery.provider.usage.used).toBe(8);expect(discovery.provider.usage.limit).toBe(20);expect(discovery.live_enabled).toBe(false);expect(discovery.schedule.enabled).toBe(0);expect(discovery.provider.source_policy).toBe('allowlist');
 await page.reload();await page.getByRole('tab',{name:'Overview',exact:true}).click();await expect(page.getByText('No eligible RFQs or buyer enquiries are available',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Analyze Existing Enquiries',exact:true}).click();await expect(page.getByRole('button',{name:'Analyze selected sources'})).toBeDisabled();await page.keyboard.press('Escape');
 await page.screenshot({path:dir+'intent-normal-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:dir+'intent-normal-mobile.png',fullPage:true});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
 await page.setViewportSize({width:1440,height:1000});await page.getByRole('link',{name:/All agents/}).click();await expect(page.getByRole('tab',{name:'Buyer (4)',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.getByTestId('agent-card')).toHaveCount(4);await expect(page.getByTestId('agent-card').filter({hasText:'Buyer Intent Signals'})).not.toContainText('Demo');
 expect(snapshots()).toEqual(before);expect(db.prepare('SELECT count(*) n FROM buyer_intent_jobs').get().n).toBe(0);expect(errors).toEqual([]);expect(blocked).toEqual([]);
 const health=await (await context.request.get('http://127.0.0.1:8000/health')).json();expect(health.buyer_intent_worker.running).toBe(true);
 fs.writeFileSync(dir+'intent-normal-browser.json',JSON.stringify({summary,discovery:{leads:discovery.total,jobs:discovery.jobs,usage:discovery.provider.usage,live_enabled:discovery.live_enabled,source_policy:discovery.provider.source_policy},business_hashes_unchanged:true,buyer_schedule:db.prepare('SELECT * FROM buyer_discovery_schedule').all(),supplier_schedule:db.prepare('SELECT * FROM discovery_schedule').all(),worker:health.buyer_intent_worker,errors,blocked,mutations:0,desktop:true,mobile:true,buyer_back:true},null,2));console.log('PASS normal Intent seven sections, genuine zero sources, gated AI, responsive layouts, Buyer Back, preserved business hashes');
}finally{db.close();await browser.close();}
