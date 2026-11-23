import {chromium,expect} from 'playwright/test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const out='../deliverables/buyer-agents';
const browser=await chromium.launch({headless:true});
const context=await browser.newContext();
await context.addCookies([{name:'cp_session',value:'qa-buyer-browser',url:'http://localhost:3026'}]);
const page=await context.newPage();
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const base='http://localhost:3026/console/admin/agents/buyer-discovery';
try {
 await page.goto(base);
 await page.getByRole('button',{name:'Settings',exact:true}).click();
 await expect(page.getByLabel('country',{exact:true})).toHaveValue('Pakistan');
 await page.getByLabel('city',{exact:true}).fill('QA Lahore');
 await Promise.all([page.waitForResponse(r=>r.url().endsWith('/settings')&&r.request().method()==='POST'),page.getByRole('button',{name:'Save Settings',exact:true}).click()]);
 await page.reload();await page.getByRole('button',{name:'Settings',exact:true}).click();
 await assert.doesNotReject(()=>page.getByLabel('city',{exact:true}).waitFor());
 await expect(page.getByLabel('city',{exact:true})).toHaveValue('QA Lahore');
 await page.getByRole('button',{name:'Buyer Leads',exact:true}).click();
 for (const [action,status] of [['approve','Approved'],['reject','Rejected'],['reopen','Pending Review'],['duplicate','Duplicate'],['reopen','Pending Review']]) {
   await page.getByRole('button',{name:action,exact:true}).click();
   await page.getByRole('heading',{name:new RegExp('QA Food Prospect.*'+status)}).waitFor();
 }
 await page.getByLabel('Link existing buyer').selectOption('1');
 await page.getByRole('heading',{name:/QA Food Prospect.*Approved/}).waitFor();
 await page.reload();await page.getByRole('button',{name:'Buyer Leads',exact:true}).click();
 await page.getByRole('heading',{name:/QA Food Prospect.*Approved/}).waitFor();
 await page.screenshot({path:out+'/qa-review-browser.png',fullPage:true});
 await page.getByRole('button',{name:'Activity & History',exact:true}).click();
 await page.getByText('Settings saved',{exact:false}).first().waitFor();
 await page.screenshot({path:out+'/qa-audit-browser.png',fullPage:true});
 await page.getByRole('button',{name:'Settings',exact:true}).click();
 await page.getByRole('button',{name:'Request resume',exact:true}).click();
 await page.getByRole('alert').filter({hasText:'403'}).waitFor();
 assert.equal(errors.length,0);
 fs.writeFileSync(out+'/qa-browser-results.json',JSON.stringify({settings:true,review_transitions:5,link:true,refresh:true,audit:true,resume_denied:true,errors},null,2));
 console.log('PASS browser settings, five review transitions, linking, refresh, audit, resume permission');
} finally {await browser.close();}
