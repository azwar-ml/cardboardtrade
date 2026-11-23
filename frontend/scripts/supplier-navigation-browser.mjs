import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import Database from 'better-sqlite3';
import {chromium} from 'playwright';
const base='http://localhost:3030',out=path.resolve('../deliverables/supplier-live-walkthrough');
const db=new Database('.qa-supplier-walkthrough-20261119/trade.db',{readonly:true});
const session=db.prepare("SELECT token FROM sessions JOIN users ON users.id=user_id WHERE role='admin' AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());assert.ok(session);db.close();
const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:1440,height:844}});
await context.addCookies([{name:'cp_session',value:session.token,url:base,httpOnly:true,sameSite:'Lax'}]);const page=await context.newPage(),report=[];
const settle=()=>page.waitForTimeout(700),y=()=>page.evaluate(()=>scrollY);
try{
 for(const width of [1440,390]){
  await page.setViewportSize({width,height:844});await page.goto(base+'/console/inventory');await page.waitForLoadState('networkidle');await page.evaluate(()=>document.fonts.ready);await settle();await page.locator('main h1').waitFor();await page.evaluate(()=>scrollTo({top:450,behavior:'instant'}));const originalSource=await y();
  if(width===390){await page.getByRole('button',{name:'Open navigation',exact:true}).click();await page.screenshot({path:path.join(out,'mobile-menu-'+(process.env.NAV_PHASE||'after')+'.png')});}
  const link=page.getByRole('link',{name:'AI Control Center',exact:true});await link.scrollIntoViewIfNeeded();const source=await y();await link.click();await page.getByRole('heading',{name:'AI Control Center',exact:true}).waitFor();await settle();assert.equal(await y(),0);
  await page.evaluate(()=>scrollTo({top:120,behavior:'instant'}));const destination=await y();await page.goBack();await page.getByRole('heading',{name:'Inventory',exact:true}).waitFor();await settle();const back=await y();await page.goForward();await page.getByRole('heading',{name:'AI Control Center',exact:true}).waitFor();await settle();const forward=await y();
  await page.screenshot({path:path.join(out,'mobile-history-'+(process.env.NAV_PHASE||'after')+'-'+width+'.png')});assert.ok(Math.abs(back-source)<3,JSON.stringify({width,source,back}));assert.ok(Math.abs(forward-destination)<3,JSON.stringify({width,destination,forward}));report.push({name:'Sidebar navigation and browser history',width,status:'PASS',originalSource,source,back,destination,forward});
 }
 await page.setViewportSize({width:1440,height:844});await page.goto(base+'/console/admin/agents/supplier-stock');await page.getByRole('tabpanel',{name:'Overview',exact:true}).waitFor();await page.waitForLoadState('networkidle');await settle();await page.evaluate(()=>scrollTo({top:150,behavior:'instant'}));const before=await y();await page.getByRole('tab',{name:'Suppliers',exact:true}).evaluate(b=>b.click());await settle();assert.equal(await y(),before);report.push({name:'Same-page tabs preserve main scroll',status:'PASS',before,after:await y()});
 await page.goto(base+'/console/inventory');await page.waitForLoadState('networkidle');await page.evaluate(()=>document.fonts.ready);await settle();await page.evaluate(()=>scrollTo({top:250,behavior:'instant'}));const main=await y();await page.mouse.move(100,300);await page.mouse.wheel(0,600);await settle();assert.equal(await y(),main);report.push({name:'Sidebar scrolling does not move the main document',status:'PASS'});
 await page.goto(base+'/console/admin/agents');await page.waitForLoadState('networkidle');await page.keyboard.press('Tab');assert.match(await page.locator(':focus').innerText(),/Skip to content/);await page.keyboard.press('Enter');assert.equal(new URL(page.url()).hash,'#main');report.push({name:'Keyboard skip-to-content remains usable',status:'PASS'});
 for(const [name,count] of [['Supplier',4],['Buyer',4],['Operations',2]]){await page.getByRole('tab',{name:`${name} (${count})`,exact:true}).click();assert.equal(await page.getByTestId('agent-card').count(),count);}report.push({name:'All three categories and ten agent routes preserved',status:'PASS'});
}catch(e){report.push({status:'FAIL',error:e.stack});throw e;}finally{fs.writeFileSync(path.join(out,'navigation-browser.json'),JSON.stringify(report,null,2));await browser.close();}
console.log(JSON.stringify(report));
