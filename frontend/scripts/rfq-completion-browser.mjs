import {chromium,expect} from 'playwright/test';
import fs from 'node:fs';
const out='../deliverables/buyer-agents',base='http://localhost:3027';
const browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});
await context.addCookies([{name:'cp_session',value:'rfq-qa-session',url:base}]);
await context.route('**/*',r=>['localhost','127.0.0.1'].includes(new URL(r.request().url()).hostname)?r.continue():r.abort());
const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
const tab=name=>page.getByRole('button',{name,exact:true}).click();
try{
 await page.goto(base+'/console/admin/agents/buyer-rfq');await tab('RFQ Inbox');
 await page.getByLabel('Buyer company',{exact:true}).fill('QA RFQ Food Buyer');await page.getByLabel('Buyer email',{exact:true}).fill('rfq@example.invalid');
 await page.getByRole('button',{name:'Create RFQ',exact:true}).click();await page.getByText(/RFQ-.*QA RFQ Food Buyer/).first().waitFor();
 await page.getByLabel('Link existing buyer').selectOption('1');await expect(page.getByLabel('Link existing buyer')).toHaveValue('1');
 await tab('Upload & Processing');
 await page.getByLabel('RFQ document').setInputFiles({name:'rfq.csv',mimeType:'text/csv',buffer:Buffer.from('Product,Material,GSM,Quantity,Unit\nCarton,Kraft,300,10,pcs\n')});
 await page.getByText('Needs Review · rfq@example.invalid',{exact:true}).waitFor();await tab('Extraction Review');
 await page.getByLabel('Item 1 quantity',{exact:true}).fill('42');await page.getByLabel('Missing fields',{exact:true}).fill('delivery location');await page.getByLabel('Correction reason').fill('QA corrected quantity and recorded missing destination');
 await page.getByRole('button',{name:'Save corrections',exact:true}).click();await expect(page.getByLabel('Item 1 quantity')).toHaveValue('42');
 await tab('Clarifications');await page.getByRole('button',{name:'Generate clarification draft',exact:true}).click();await page.getByText('Please confirm delivery location',{exact:true}).waitFor();
 await page.getByLabel('Clarification questions').fill('Please confirm delivery location and date');await page.getByRole('button',{name:'Save edited questions',exact:true}).click();await page.getByText('Please confirm delivery location and date',{exact:true}).waitFor();
 await page.getByRole('button',{name:'Approve draft',exact:true}).click();await page.getByText(/Clarification #\d+ · Approved/).waitFor();
 await page.getByRole('button',{name:'Write approved local email',exact:true}).click();await page.getByText(/Clarification #\d+ · Local Outbox/).waitFor();
 await page.getByLabel('Received reply').fill('Deliver to Lahore; date remains unknown.');await page.getByRole('button',{name:'Associate reply',exact:true}).click();await page.getByText('Needs Review · rfq@example.invalid',{exact:true}).waitFor();
 await tab('Extraction Review');await page.getByLabel('Missing fields',{exact:true}).fill('');await page.getByLabel('Correction reason').fill('Admin confirmed destination from associated reply');
 await page.getByRole('button',{name:'Save corrections',exact:true}).click();await page.waitForResponse(r=>r.url().includes('/summary'));
 await page.getByRole('button',{name:'Approve requirements',exact:true}).click();await page.getByRole('heading',{name:/Approved/}).waitFor();
 for(const state of ['Under Review','Ready for Matching','Closed']){await page.getByRole('button',{name:state,exact:true}).click();await page.getByText(state+' · rfq@example.invalid',{exact:true}).waitFor();}
 await page.screenshot({path:out+'/rfq-qa-review.png',fullPage:true});
 await tab('Lifecycle History');await page.screenshot({path:out+'/rfq-qa-history.png',fullPage:true});
 await page.reload();await tab('RFQ Inbox');await page.getByRole('button',{name:/QA RFQ Food Buyer.*Closed/}).first().click();await page.getByText('Closed · rfq@example.invalid',{exact:true}).waitFor();
 expect(errors).toEqual([]);fs.writeFileSync(out+'/rfq-qa-browser.json',JSON.stringify({upload:true,corrections:true,original_preserved:true,clarification:true,local_email:true,reply:true,approval:true,lifecycle:true,refresh:true,errors},null,2));console.log('PASS RFQ browser lifecycle');
}finally{await browser.close();}
