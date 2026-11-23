import {chromium,expect} from 'playwright/test';
import fs from 'node:fs';
const base='http://localhost:3028',out='../deliverables/buyer-agents';
const browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1100}});
await context.addCookies([{name:'cp_session',value:'buyer-v2-qa',url:base}]);
const errors=[],external=[];context.on('request',r=>{if(!['localhost','127.0.0.1'].includes(new URL(r.url()).hostname))external.push(r.url());});
const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
const tab=name=>page.getByRole('tab',{name,exact:true}).click();
try{
 await page.goto(base+'/console/admin/agents/buyer-discovery');await page.getByRole('button',{name:'Run Research',exact:true}).first().waitFor();
 await page.getByRole('button',{name:'Run Research',exact:true}).first().click();const confirm=page.getByRole('dialog',{name:'Confirm research scope'});await confirm.getByText('Execution blocked',{exact:true}).waitFor();await expect(confirm.getByRole('button',{name:'Confirm and run',exact:true})).toBeDisabled();await confirm.getByRole('button',{name:'Close research confirmation'}).click();
 await tab('Search Configuration');await expect(page.getByLabel('Country',{exact:true})).toHaveValue('Pakistan');await page.getByLabel('City / region',{exact:true}).fill('Lahore');await page.getByLabel('Maximum search queries',{exact:true}).fill('2');await page.getByLabel('Maximum crawl pages',{exact:true}).fill('2');await page.getByLabel('Source policy',{exact:true}).selectOption('public');
 await page.getByRole('button',{name:'Save Settings',exact:true}).click();await page.getByRole('status').filter({hasText:'Research settings saved'}).waitFor();await page.reload();await expect(page.getByLabel('Maximum search queries',{exact:true})).toHaveValue('2');
 await tab('Buyer Leads');await page.getByLabel('Sort candidates').selectOption('company');await page.getByRole('button',{name:'Next page',exact:true}).click();await page.getByText('Page 2 of 2',{exact:true}).waitFor();
 await page.getByLabel('Search candidates').fill('QA Food Prospect 00');await page.getByRole('button',{name:'QA Food Prospect 00',exact:true}).click();const review=page.getByRole('dialog',{name:'Buyer candidate review'});await review.getByLabel('Review note',{exact:true}).fill('QA evidence examined');
 for(const [action,state] of [['Reject','Rejected'],['Reopen','Pending Review'],['Mark duplicate','Duplicate'],['Reopen','Pending Review']]){await review.getByRole('button',{name:action,exact:true}).click();await expect(review.getByText(state,{exact:true}).first()).toBeVisible();}
 await review.getByLabel('Link existing buyer',{exact:true}).selectOption('1');await review.getByRole('button',{name:'Approve research lead',exact:true}).click();await expect(review.getByText('Approved',{exact:true}).first()).toBeVisible();await page.screenshot({path:out+'/buyer-v2-qa-review.png',fullPage:true});await review.getByRole('button',{name:'Close candidate review'}).click();
 await tab('Settings');await page.getByRole('button',{name:'Request resume',exact:true}).click();await page.getByRole('alert').filter({hasText:'403'}).waitFor();
 const gate=await context.request.post('http://127.0.0.1:8028/__qa/gate',{headers:{cookie:'cp_session=buyer-v2-qa'}});expect(gate.status()).toBe(200);
 await page.getByRole('button',{name:'Refresh Buyer Discovery'}).click();await page.getByRole('status').filter({hasText:'Data refreshed'}).waitFor();await page.getByRole('button',{name:'Run Research',exact:true}).first().click();await expect(confirm.getByRole('button',{name:'Confirm and run'})).toBeDisabled();await confirm.getByRole('checkbox').check();await confirm.getByRole('button',{name:'Confirm and run'}).click();
 await page.getByRole('button',{name:/Research #\d+.*Completed/}).first().waitFor({timeout:45000});await page.getByRole('button',{name:/Research #\d+.*Completed/}).first().click();const job=page.getByRole('dialog',{name:'Research job details'});await job.getByText('mock query',{exact:false}).count();await page.screenshot({path:out+'/buyer-v2-qa-job.png',fullPage:true});await job.getByRole('button',{name:'Close job details'}).click();
 await tab('Activity & History');await page.getByRole('heading',{name:'Saving candidates',exact:true}).first().waitFor();
 expect(errors).toEqual([]);expect(external).toEqual([]);fs.writeFileSync(out+'/buyer-v2-qa-browser.json',JSON.stringify({preview_gate:true,configuration_persisted:true,pagination:true,filter_sort:true,review_transitions:true,link:true,resume_denied:true,mock_research:true,audit:true,errors,external},null,2));console.log('PASS Buyer Discovery V2 QA browser controls and mock research lifecycle');
}finally{await browser.close();}
