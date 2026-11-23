import assert from "node:assert/strict";
import Database from "better-sqlite3";
import { chromium } from "playwright";

const db = new Database("data/trade.db", {readonly:true,fileMustExist:true});
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
assert.equal(db.prepare("SELECT status FROM stock_messages WHERE id=1").get().status,"Quarantined");
db.close();
assert.ok(session,"An active local Admin session is required");
const browser = await chromium.launch();
try {
  const base = "http://localhost:3000";
  const context = await browser.newContext({viewport:{width:1440,height:950}});
  await context.addCookies([{name:"cp_session",value:session.token,url:base,httpOnly:true}]);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("response",response=>{
    const url = new URL(response.url());
    if (url.origin === base && response.status()>=400) console.log(response.status(),url.pathname);
  });
  const response = await page.goto(base+"/console/admin/email-operations");
  console.log("Email Operations document",response.status());
  const overview = await context.request.get(base+"/api/console/stock/email-overview");
  console.log("Email overview proxy",overview.status());
  if (process.argv.includes("--diagnose")) returnReport();
  else {
    assert.equal(response.status(),200);
    assert.equal(overview.status(),200);
    const data = await overview.json();
    console.log("Normal counts",data.counts);
    await page.getByText("Ambiguous thread, unauthenticated or unknown sender",{exact:true}).waitFor();
    for (const [label,key] of [["Incoming","incoming_emails"],["Outgoing","outgoing_emails"],
      ["Delivered","delivered"],["Quarantined","quarantined"],["Failed / bounced","failed_or_bounced"]]) {
      const tile = page.getByText(label,{exact:true}).first().locator("..");
      assert.equal(await tile.locator("p").first().textContent(), String(data.counts[key]), label);
    }
    for (const name of ["Refresh","Compose","Drafts","Outbox"]) {
      await page.getByRole("button",{name,exact:true}).click();
    }
    await page.getByRole("heading",{name:"Outbox & Sent"}).waitFor();
    await page.getByRole("button",{name:"Overview",exact:true}).click();
    await page.screenshot({path:"../.tmp/normal-email-desktop.png",fullPage:true});
    await page.setViewportSize({width:390,height:844});
    await page.screenshot({path:"../.tmp/normal-email-mobile.png",fullPage:true});
    const workflow = await context.request.get(base+"/api/console/stock/workflow-console");
    console.log("Workflow console API",workflow.status());
    assert.equal(workflow.status(),200);
    await page.goto(base+"/console/admin/agents");
    await page.getByText("Supplier (4)",{exact:true}).waitFor();
    assert.equal(await page.getByRole("heading",{name:"Workflow monitor"}).count(),0);
    for(const id of ["supplier-discovery","supplier-qualification","supplier-catalog","supplier-stock",
      "buyer-discovery","buyer-intent","buyer-matching","buyer-rfq"]) {
      const result = await page.goto(base+"/console/admin/agents/"+id);
      await page.waitForLoadState("networkidle",{timeout:10000}).catch(()=>{});
      console.log(id,result.status(),await page.locator("main h1").first().textContent({timeout:3000}).catch(()=>null));
    }
    assert.deepEqual(errors,[]);
  }
  function returnReport(){console.log("Browser exceptions",errors.length);}
} finally {
  await browser.close();
}
