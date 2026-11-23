import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import Database from 'better-sqlite3';
import { chromium } from 'playwright';
const data=path.resolve('.qa-supplier-walkthrough-20261119'), out=path.resolve('../deliverables/supplier-live-walkthrough');
const phase=process.env.SCROLL_PHASE||'before', base='http://localhost:3030';
const db=new Database(path.join(data,'trade.db'),{readonly:true});
const session=db.prepare("SELECT token FROM sessions JOIN users ON users.id=sessions.user_id WHERE users.role='admin' AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());
assert.ok(session,'Copied Admin session required'); db.close();
const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1440,height:960}});
await context.addCookies([{name:'cp_session',value:session.token,url:base,httpOnly:true,sameSite:'Lax'}]);
const page=await context.newPage();
const routes=['/console','/console/admin/agents/supplier-discovery','/console/admin/agents/supplier-qualification','/console/admin/agents/supplier-catalog','/console/admin/agents/supplier-stock','/console/inventory','/console/admin/agents'];
const results=[];
for(const width of [1440,390]){
 await page.setViewportSize({width,height:844});
 for(let i=1;i<routes.length;i++){
  await page.goto(base+routes[i-1]); await page.locator('main h1').waitFor();
  for(const offset of [15,80,400]){
   await page.evaluate(y=>window.scrollTo({top:y,behavior:'instant'}),offset);
   // Exercise a real Next Link in the persistent console without fabricating a route element.
   // Available sidebar targets; agent-to-agent transitions use the existing All agents/card links.
   const destination=routes[i];
   const anchor=page.locator(`a[href="${destination}"]`).first();
   if(await anchor.count()) await anchor.evaluate(a=>a.click());
   else {
    const back=page.locator('a[href="/console/admin/agents"]').first();
    await back.evaluate(a=>a.click()); await page.locator(`[data-agent-id="${destination.split('/').pop()}"]`).click();
   }
   await page.waitForURL(base+destination); await page.locator('main h1').waitFor();
   await page.waitForTimeout(700);
   const observed=await page.evaluate(()=>({scrollY,headingTop:document.querySelector('main h1').getBoundingClientRect().top,mainTop:document.querySelector('main').getBoundingClientRect().top}));
   results.push({width,from:routes[i-1],to:destination,offset,...observed});
   if(observed.scrollY>1 || offset===80) await page.screenshot({path:path.join(out,`scroll-${phase}-${width}-${i}-${offset}.png`)});
   await page.goto(base+routes[i-1]);await page.locator('main h1').waitFor();
  }
 }
}
fs.writeFileSync(path.join(out,`scroll-${phase}.json`),JSON.stringify(results,null,2));
console.log(JSON.stringify({phase,cases:results.length,retained:results.filter(r=>r.scrollY>1)}));
await browser.close();
