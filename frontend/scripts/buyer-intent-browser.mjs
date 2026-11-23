import {chromium,expect} from 'playwright/test';
import fs from 'node:fs';
const root='http://127.0.0.1:3029',api=root+'/api/console/buyer-intent';
const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1440,height:1000}});
await context.addCookies([{name:'cp_session',value:'intent-qa-admin',url:root}]);
const page=await context.newPage(),errors=[],checks=[];page.on('pageerror',e=>errors.push(e.message));
await context.route('**/*',r=>['localhost','127.0.0.1'].includes(new URL(r.request().url()).hostname)?r.continue():r.abort());
const tab=async name=>page.getByRole('tab',{name,exact:true}).click();
const detail=()=>page.getByRole('dialog').filter({has:page.getByRole('heading',{name:'QA Packaging Buyer',exact:true})});
const close=async()=>page.getByRole('button',{name:'Close intent assessment'}).click();
async function analyze(type,id){
 await page.getByRole('button',{name:'Analyze Existing Enquiries',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'Analyze authorized sources',exact:true});
 await dialog.getByLabel(new RegExp(type+' '+id)).check();
 await dialog.getByRole('button',{name:'Analyze selected sources'}).click();
 await expect.poll(async()=>{const r=await context.request.get(api+'/jobs');return (await r.json()).items.filter(j=>j.source_type===type&&j.source_id===id)[0]?.status;}).toBe('Completed');
 await page.getByRole('button',{name:'Refresh Buyer Intent'}).click();
}
async function openFirst(id='QA-INTENT-E1',current=true){await tab('Buyer Signals');const row=page.getByRole('row').filter({hasText:id});if(current)await expect(row.getByText('Source changed',{exact:true})).toHaveCount(0);await row.getByRole('button',{name:'Inspect signal',exact:true}).click();await expect(detail()).toBeVisible();}
try{
 await page.goto(root+'/console/admin/agents/buyer-intent');await expect(page.getByRole('heading',{name:'Buyer Intent Signals',exact:true})).toBeVisible();
 for(const t of ['Overview','Buyer Signals','Opportunities','Requirement Changes','Follow-Up Queue','Activity History','Settings'])await tab(t);checks.push('seven sections');
 await analyze('enquiry','QA-INTENT-E1');await openFirst();
 await expect(detail().getByText(/^(1000|2500) boxes$/).first()).toBeVisible();
 await page.getByRole('button',{name:'Approve assessment',exact:true}).click();await expect(detail().getByRole('alert')).toContainText('reason');checks.push('server validation feedback');
 await page.getByLabel('Intent review reason').fill('QA evidence confirms explicit buyer request');
 await page.getByLabel('Manual priority',{exact:true}).fill('85');await page.getByRole('button',{name:'Save priority override'}).click();
 await expect(detail().getByText('85/100',{exact:true})).toBeVisible();
 for(const [button,state] of [['Reject assessment','Rejected'],['Reopen assessment','Pending Review'],['Approve assessment','Approved']]){
  await page.getByRole('button',{name:button,exact:true}).click();await expect(detail().getByText(state,{exact:true}).first()).toBeVisible();
 }
 await page.screenshot({path:'../deliverables/buyer-agents/intent-qa-review.png',fullPage:true});await close();await page.reload();await openFirst();await expect(detail().getByText('85/100',{exact:true})).toBeVisible();await close();checks.push('priority reject reopen approve persistence');
 await tab('Opportunities');await expect(page.getByRole('row').filter({hasText:'QA-INTENT-E1'}).getByRole('button',{name:'Inspect signal',exact:true})).toBeVisible();checks.push('real deterministic opportunity');
 await tab('Follow-Up Queue');
 for(const [index,button,state] of [[0,'Review recommendation','Reviewed'],[1,'Dismiss','Dismissed'],[2,'Defer','Deferred']]){
  const recs=(await (await context.request.get(api+'/followups')).json()).items.filter(r=>r.source_id==='QA-INTENT-E1'&&!r.stale);
  const id=recs[index%recs.length].id;const reason=page.getByLabel('Follow-up '+id+' reason',{exact:true});const card=page.locator('div').filter({has:reason}).filter({has:page.getByRole('button',{name:button,exact:true})}).last();
  await reason.fill('QA internal action disposition');
  if(state==='Deferred'){await page.getByLabel('Follow-up '+id+' due',{exact:true}).fill('2099-01-01T12:00');await page.getByLabel('Follow-up '+id+' assignee',{exact:true}).selectOption('2');}
  await card.getByRole('button',{name:button,exact:true}).click();
  await expect.poll(async()=>((await (await context.request.get(api+'/followups')).json()).items.find(r=>r.id===id).status)).toBe(state);
 }
 await page.screenshot({path:'../deliverables/buyer-agents/intent-qa-followups.png',fullPage:true});checks.push('followup review dismiss defer assign');
 await context.request.post('http://127.0.0.1:8029/qa/change');await page.getByRole('button',{name:'Refresh Buyer Intent'}).click();await openFirst('QA-INTENT-E1',false);await expect(detail().getByText('Source / policy changed',{exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Approve assessment',exact:true})).toBeDisabled();await close();
 await analyze('enquiry','QA-INTENT-E1');await tab('Requirement Changes');await expect(page.getByText(/quantity · assessment/i).first()).toBeVisible();await page.screenshot({path:'../deliverables/buyer-agents/intent-qa-changes.png',fullPage:true});checks.push('source change stale guard immutable before-after');
 const rfq=(await (await context.request.get(api+'/sources')).json()).items.find(s=>s.source_type==='rfq');await analyze('rfq',rfq.source_id);await openFirst(rfq.source_id);
 await page.getByLabel('Intent review reason').fill('QA RFQ classification reviewed; missing requirements retained');await page.getByRole('button',{name:'Approve assessment',exact:true}).click();await expect(page.getByRole('button',{name:'Create RFQ clarification draft'})).toBeEnabled();
 await page.getByRole('button',{name:'Create RFQ clarification draft'}).click();await expect(page.getByRole('status')).toContainText('Clarification draft linked');await close();checks.push('existing RFQ clarification bridge draft only');
 await tab('Activity History');await expect(page.getByText('Intent Approved',{exact:true}).first()).toBeVisible();checks.push('durable audit history');
 await tab('Settings');await page.getByLabel('Analysis limit',{exact:true}).fill('8');await page.getByRole('button',{name:'Save Settings',exact:true}).click();await expect(page.getByRole('status')).toContainText('settings saved');await page.reload();await tab('Settings');await expect(page.getByLabel('Analysis limit',{exact:true})).toHaveValue('8');checks.push('settings save refresh persistence');
 const owner=await browser.newContext();await owner.addCookies([{name:'cp_session',value:'intent-qa-owner',url:root}]);const sales=await owner.newPage();await sales.goto(root+'/console/admin/agents/buyer-intent');await sales.getByRole('tab',{name:'Settings',exact:true}).click();await expect(sales.getByRole('button',{name:'Save Settings',exact:true})).toBeDisabled();
 expect((await owner.request.post(api+'/settings',{data:{}})).status()).toBe(403);await owner.close();
 const other=await browser.newContext();await other.addCookies([{name:'cp_session',value:'intent-qa-other',url:root}]);expect((await (await other.request.get(api+'/signals')).json()).items).toEqual([]);expect((await other.request.get(api+'/signals/1')).status()).toBe(403);await other.close();checks.push('Sales ownership and Admin settings permissions');
 await tab('Overview');await page.screenshot({path:'../deliverables/buyer-agents/intent-qa-overview.png',fullPage:true});expect(errors).toEqual([]);
 fs.writeFileSync('../deliverables/buyer-agents/intent-qa-browser.json',JSON.stringify({environment:'isolated .qa-intent-stage4 / 3029 / 8029',checks,errors,external_calls:0,summary:await (await context.request.get(api+'/summary')).json()},null,2));console.log('PASS Intent QA browser:',checks.join('; '));
}finally{await browser.close();}
