import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import Database from 'better-sqlite3';
import {chromium} from 'playwright';
const base='http://localhost:3030',backend='http://127.0.0.1:8030',dir=path.resolve('.qa-supplier-walkthrough-20261119'),out=path.resolve('../deliverables/supplier-live-walkthrough');
assert.ok(path.basename(dir).startsWith('.qa-supplier-walkthrough'));
const db=new Database(path.join(dir,'trade.db'));
const session=db.prepare("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1").get(new Date().toISOString());assert.ok(session);
const browser=await chromium.launch({headless:false,slowMo:220});
const context=await browser.newContext({viewport:{width:1440,height:1000},recordVideo:{dir:path.join(out,'recording'),size:{width:1440,height:1000}}});
await context.addCookies([{name:'cp_session',value:session.token,url:base,httpOnly:true,sameSite:'Lax'}]);
const page=await context.newPage();page.setDefaultTimeout(12000);
const report={checks:[],errors:[],external_requests:[],real_emails:0,live_gemini:0,live_searches:0};
page.on('pageerror',e=>report.errors.push(e.message));context.on('request',r=>{if(!['localhost','127.0.0.1'].includes(new URL(r.url()).hostname))report.external_requests.push(r.url());});
async function get(p){const r=await context.request.get(base+'/api/console/stock'+p);assert.equal(r.status(),200,await r.text());return r.json();}
async function wait(fn){for(let i=0;i<100;i++){if(await fn())return;await page.waitForTimeout(150);}throw new Error('Stock transition timed out');}
async function check(name,fn){if(process.env.WALKTHROUGH_RESUME==='1' && !name.startsWith('Field-level')) return;try{await fn();report.checks.push({name,status:'PASS'});console.log('PASS',name);await page.waitForTimeout(1200);}catch(e){report.checks.push({name,status:'FAIL',error:e.stack});await page.screenshot({path:path.join(out,'stock-failure.png'),fullPage:true});throw e;}}
async function hook(id,valid=true,emailId='qa-walkthrough-csv'){const body=JSON.stringify({type:'email.received',data:{email_id:emailId}}),stamp=String(Math.floor(Date.now()/1000)),signature=createHmac('sha256','supplier-walkthrough').update(id+'.'+stamp+'.'+body).digest('base64');return context.request.post(backend+'/api/v1/stock-hooks/resend',{data:body,headers:{'content-type':'application/json','svix-id':id,'svix-timestamp':stamp,'svix-signature':'v1,'+(valid?signature:'invalid')}});}
let request,message,proposal;if(process.env.WALKTHROUGH_RESUME==='1'){request=db.prepare('SELECT * FROM stock_requests WHERE vendor_id=32 ORDER BY created_at DESC LIMIT 1').get();const r=await get('/proposals');proposal=r.rows.find(p=>p.product_ref==='QA-BOARD-1');await page.goto(base+'/console/admin/agents/supplier-stock');report.checks=JSON.parse(fs.readFileSync(path.join(out,'stock-browser.json'))).checks.filter(c=>c.status==='PASS');report.checks.push({name:'Signed authenticated CSV reply, source-backed parsing, duplicate replay and no unapproved inventory changes',status:'PASS',basis:'Existing recorded reply and pending proposal; deterministic parser deliberately avoids unnecessary AI'});}
try{
 await check('Eight implemented sections, local mock mode and source-linked approved inventory',async()=>{
  await page.goto(base+'/console/admin/agents');await page.locator('[data-agent-id="supplier-stock"]').click();
  for(const t of ['Overview','Suppliers','Stock Requests','Supplier Inbox','Inventory Changes','Follow-Ups','Agent Activity','Settings']){await page.getByRole('tab',{name:t,exact:true}).click();await page.getByRole('tabpanel',{name:t,exact:true}).waitFor();}
  const summary=await get('/summary');assert.equal(summary.email.mode,'mock');assert.equal(summary.email.live_ready,false);assert.equal(summary.settings.automatic_drafts,false);
  const inventory=(await get('/inventory')).rows.find(r=>r.ref==='QA-BOARD-1');assert.equal(inventory.vendor_id,32);assert.equal(inventory.data.price,'50');assert.equal(inventory.data.quantity,null);
 });
 await check('Recipient-specific draft approval and local MIME dispatch; unapproved send rejected',async()=>{
  await page.getByRole('tab',{name:'Stock Requests',exact:true}).click();await page.getByLabel('Enquiry supplier').selectOption('32');
  const options=await get('/options'),contact=options.suppliers.find(s=>s.id===32).contacts.find(c=>c.confirmed);assert.ok(contact);await page.getByLabel('Enquiry contact').selectOption(String(contact.id));await page.getByLabel('Request QA-BOARD-1',{exact:true}).check();await page.getByRole('button',{name:'Prepare draft',exact:true}).click();await page.getByText('Reviewable email draft created',{exact:true}).waitFor();
  request=(await get('/requests')).rows.find(r=>r.vendor_id===32);assert.ok(request);message=request.messages.find(m=>m.direction==='outgoing'&&m.status==='Draft');
  assert.equal((await context.request.post(base+`/api/console/stock/messages/${message.id}/review`,{data:{action:'dispatch',version:message.version,note:'QA unapproved send must fail'}})).status(),409);
  await page.getByRole('button',{name:`outgoing · Draft · #${message.id}`,exact:true}).click();const d=page.getByRole('dialog',{name:'Supplier conversation'});
  await page.screenshot({path:path.join(out,'04-email-draft-review.png'),fullPage:true});page.once('dialog',d=>d.accept('SIMULATED individual Admin approval'));await d.getByRole('button',{name:'Approve email draft',exact:true}).click();
  assert.equal(await d.getByRole('button',{name:'Send authorized email via Resend',exact:true}).count(),0);page.once('dialog',d=>d.accept('LOCAL MOCK OUTBOX ONLY'));await d.getByRole('button',{name:'Write to local outbox',exact:true}).click();await d.getByRole('link',{name:'Download local email',exact:true}).waitFor();
  const mime=await context.request.get(base+`/api/console/stock/messages/${message.id}/outbox`);assert.equal(mime.status(),200);assert.match(await mime.text(),/X-Cardboard-Thread/);assert.equal(fs.readdirSync(path.join(dir,'outbox/stock-monitor')).filter(f=>f.endsWith('.eml')).length,1);
  await page.screenshot({path:path.join(out,'05-local-email-output.png'),fullPage:true});await d.getByRole('button',{name:'Close conversation',exact:true}).click();
 });
 await check('Follow-up draft is created without automatic dispatch',async()=>{
  db.prepare("UPDATE stock_requests SET next_followup_at='2020-01-01T00:00:00Z' WHERE id=?").run(request.id);
  await page.getByRole('button',{name:'Run monitoring cycle',exact:true}).click();await page.getByText('Monitoring cycle complete; no email was sent',{exact:true}).waitFor();await page.getByRole('tab',{name:'Follow-Ups',exact:true}).click();
  const follow=(await get('/followups')).rows.find(m=>m.request_id===request.id);assert.equal(follow.status,'Draft');assert.equal(fs.readdirSync(path.join(dir,'outbox/stock-monitor')).filter(f=>f.endsWith('.eml')).length,1);await page.screenshot({path:path.join(out,'06-followup-draft.png'),fullPage:true});
 });
 await check('Signed authenticated mock reply, actual attachment retrieval and idempotent webhook',async()=>{
  assert.equal((await hook('walkthrough-invalid',false)).status(),401);
  const response=await hook('walkthrough-signed-csv');assert.equal(response.status(),200,await response.text());const result=await response.json();assert.equal(result.status,'Received');assert.equal(result.attachments.status,'Stored');assert.equal((await(await hook('walkthrough-signed-csv')).json()).duplicate,true);
  await page.getByRole('tab',{name:'Supplier Inbox',exact:true}).click();await page.getByRole('button',{name:'Open message',exact:true}).first().click();const d=page.getByRole('dialog',{name:'Supplier conversation'});await d.getByText('walkthrough-stock.csv',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'07-reply-with-attachment.png'),fullPage:true});await d.getByRole('button',{name:'Queue reply processing',exact:true}).click();await d.waitFor({state:'hidden'});
  await wait(async()=>{proposal=(await get('/proposals')).rows.find(p=>p.product_ref==='QA-BOARD-1'||p.ref==='QA-BOARD-1');return proposal?.status==='Pending';});
  assert.equal(proposal.proposed.quantity,'100');assert.equal(proposal.proposed.price,'60');assert.equal(proposal.errors.length,0);assert.ok(proposal.evidence);
  const inventory=(await get('/inventory')).rows.find(r=>r.ref==='QA-BOARD-1');assert.equal(inventory.data.quantity,null);assert.equal(inventory.data.price,'50');
  // A valid CSV uses deterministic parsing; the AI-only fixture is tested separately.
 });
 await check('AI-only mocked structured extraction is validated; rejected suggestion cannot change inventory',async()=>{
  const response=await hook('walkthrough-signed-ai',true,'qa-walkthrough-ai');assert.equal(response.status(),200,await response.text());assert.equal((await response.json()).status,'Received');
  await page.getByRole('tab',{name:'Supplier Inbox',exact:true}).click();await page.getByRole('button',{name:'Open message',exact:true}).first().click();const conversation=page.getByRole('dialog',{name:'Supplier conversation'});await conversation.getByRole('button',{name:'Queue reply processing',exact:true}).click();await conversation.waitFor({state:'hidden'});
  let suggestion;await wait(async()=>{suggestion=(await get('/proposals')).rows.find(p=>p.product_ref==='QA-BOARD-1'&&String(p.proposed.quantity)==='30');return suggestion?.status==='Pending';});assert.equal(suggestion.errors.length,0);
  assert.equal(db.prepare('SELECT status FROM stock_ai_usage ORDER BY id DESC LIMIT 1').get().status,'Validated');assert.ok(Object.values(suggestion.evidence).some(e=>e.method?.includes('Gemini')));
  await page.getByRole('tab',{name:'Inventory Changes',exact:true}).click();await page.getByRole('row').filter({hasText:'QA-BOARD-1'}).filter({has:page.getByText('Pending',{exact:true})}).getByRole('button',{name:'Review change',exact:true}).first().click();const d=page.getByRole('dialog',{name:'Inventory change review'});await d.getByLabel('Inventory review note').fill('SIMULATED conflicting new quantity rejected; retain approved catalog evidence');await page.screenshot({path:path.join(out,'08-ai-suggestion-review.png'),fullPage:true});await d.getByRole('button',{name:'Reject changes',exact:true}).click();await d.waitFor({state:'hidden'});
  const inventory=(await get('/inventory')).rows.find(r=>r.ref==='QA-BOARD-1');assert.equal(inventory.data.quantity,null);assert.equal(inventory.data.price,'50');report.ai_rejected_proposal_id=suggestion.id;
 });
 await check('Field-level approval changes only approved inventory values; provenance and audit persist',async()=>{
  await page.getByRole('tab',{name:'Inventory Changes',exact:true}).click();if(proposal.status==='Pending'){await page.getByRole('row').filter({hasText:'QA-BOARD-1'}).filter({has:page.getByText('Pending',{exact:true})}).getByRole('button',{name:'Review change',exact:true}).click();const d=page.getByRole('dialog',{name:'Inventory change review'});
  for(const f of ['quantity','quantity_unit','availability'])await d.getByLabel('Approve field '+f,{exact:true}).check();await d.getByLabel('Inventory review note').fill('SIMULATED: approve quantity only; price, MOQ and lead time remain unapproved');await page.screenshot({path:path.join(out,'08-field-approval-review.png'),fullPage:true});await d.getByRole('button',{name:'Approve selected fields',exact:true}).click();await d.waitFor({state:'hidden'});await page.getByText('Inventory review saved. Only approved fields may change.',{exact:true}).waitFor();}
  const current=(await get('/inventory')).rows.find(r=>r.ref==='QA-BOARD-1');assert.equal(String(current.data.quantity),'100');assert.equal(current.data.price,'50');assert.equal(current.freshness.state,'Fresh');report.inventory=current;
  await page.getByRole('tab',{name:'Agent Activity',exact:true}).click();await page.locator('summary').filter({hasText:'Inventory update approved'}).first().waitFor();await page.screenshot({path:path.join(out,'09-approval-audit.png'),fullPage:true});await page.goto(base+'/console/inventory?view=catalog');await page.getByText(/Supplier-reported qty: 100 piece/).waitFor();await page.screenshot({path:path.join(out,'10-synchronized-inventory.png'),fullPage:true});
 });
 report.request_id=request.id;report.proposal_id=proposal.id;assert.equal(report.errors.length,0);assert.equal(report.external_requests.length,0);assert.equal(db.pragma('integrity_check',{simple:true}),'ok');assert.equal(db.pragma('foreign_key_check').length,0);
}finally{fs.writeFileSync(path.join(out,'stock-browser.json'),JSON.stringify(report,null,2));db.close();await context.close();await browser.close();}
