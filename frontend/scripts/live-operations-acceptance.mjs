import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {mkdir} from "node:fs/promises";
import {resolve} from "node:path";
import Database from "better-sqlite3";
import {chromium} from "playwright";

const origin = "http://localhost:3000";
const folder = resolve("../deliverables/integration/live-browser");
await mkdir(folder,{recursive:true});
const sha = input=>createHash("sha256").update(input).digest("hex");
const filename = resolve("data/trade.db");
const health = await (await fetch("http://127.0.0.1:8000/health")).json();
assert.equal(health.database_fingerprint,sha(filename.replaceAll("\\","/").toLowerCase()));
const db = new Database(filename,{readonly:true,fileMustExist:true});
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
assert.ok(session,"Active normal Admin session required");
const record = db.prepare("SELECT * FROM stock_messages WHERE id=1").get();
assert.equal(record.status,"Quarantined");
const draft = db.prepare("SELECT id,revision FROM email_drafts WHERE subject=?")
  .get("[TEST] Cardboard Package attachment verification");
const attachments = db.prepare("SELECT id,filename,size,content_hash FROM email_draft_attachments WHERE message_id=?").all(draft.id);
db.close();
const browser = await chromium.launch();
try {
  const context = await browser.newContext();
  await context.addCookies([{name:"cp_session",value:session.token,url:origin,httpOnly:true}]);
  const page = await context.newPage();
  const errors = [];
  const failures = [];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",message=>{if(message.type()==="error")errors.push(message.text());});
  page.on("response",response=>{
    const url=new URL(response.url());
    if (url.origin===origin && url.pathname.startsWith("/api/console/") && response.status()>=400)
      failures.push([response.status(),url.pathname]);
  });
  const modules = [
    ["supplier-discovery","discovery"],["supplier-qualification","qualification"],
    ["supplier-catalog","catalog"],["supplier-stock","stock"],
    ["buyer-discovery","buyer-discovery"],["buyer-rfq","buyer-rfq"],
    ["buyer-intent","buyer-intent"],["buyer-matching","buyer-matching"],
    ["email-operations","stock/email-overview"],
  ];
  for(const [id,api] of modules) {
    const email=id==="email-operations";
    const path="/console/admin/"+(email?id:"agents/"+id);
    const response=await context.request.get(origin+"/api/console/"+api+(email?"":"/summary"));
    assert.equal(response.status(),200,api);
    const summary=await response.json();
    if (id==="supplier-discovery") console.log(JSON.stringify({discoveryStatus:summary.agent_status,
      providerConfigured:summary.configuration.search_configured,providerCheck:summary.provider_check.status,
      used:summary.search_usage.used,limit:summary.search_usage.limit}));
    if (id==="buyer-matching") console.log(JSON.stringify({inventory:summary.inventory.code,eligible:summary.inventory.eligible,
      legacyExcluded:summary.inventory.excluded_legacy_items}));
    const viewports={desktop:{width:1440,height:950},mobile:{width:390,height:844}};
    const widths={};
    for(const [label,size] of Object.entries(viewports)) {
      await page.setViewportSize(size);
      assert.equal((await page.goto(origin+path)).status(),200,id);
      await page.locator("main h1").first().waitFor();
      await page.waitForLoadState("networkidle").catch(()=>{});
      widths[label]=await page.evaluate(()=>({viewport:innerWidth,document:document.documentElement.scrollWidth}));
      await page.screenshot({path:resolve(folder,id+"-"+label+".png"),fullPage:true});
      if (label==="desktop") {
        const tabs=await page.getByRole("tab").allTextContents();
        for(const tab of tabs){
          await page.getByRole("tab",{name:tab,exact:true}).click();
          await page.waitForLoadState("networkidle").catch(()=>{});
        }
        console.log(JSON.stringify({id,tabControls:tabs}));
      }
    }
    console.log(JSON.stringify({id,path,summary:response.status(),widths}));
  }
  const overview=await (await context.request.get(origin+"/api/console/stock/email-overview")).json();
  assert.equal(overview.rows.find(row=>row.id===1)?.quarantine_reason,"Ambiguous thread, unauthenticated or unknown sender");
  console.log(JSON.stringify({counts:overview.counts,email:{
    keyConfigured:overview.email.key_configured,signatureConfigured:overview.email.webhook_configured,
    liveSend:overview.email.live_ready,inbound:overview.email.inbound_enabled}}));
  await page.getByRole("button",{name:"Drafts",exact:true}).click();
  await page.getByRole("button",{name:"Open draft",exact:true}).first().click();
  for (const attachment of attachments) {
    const link=page.getByRole("link",{name:attachment.filename,exact:true});
    const response=await context.request.get(origin+await link.getAttribute("href"));
    assert.equal(response.status(),200);
    const bytes=await response.body();
    assert.equal(bytes.length,attachment.size);
    assert.equal(sha(bytes),attachment.content_hash);
  }
  await page.getByRole("button",{name:"View Approval History",exact:true}).click();
  await page.locator("summary").filter({hasText:new RegExp("^Approved · Revision "+draft.revision)}).waitFor();
  console.log(JSON.stringify({draft:draft.id,revision:draft.revision,verified_attachments:attachments.length,errors,failures}));
  assert.deepEqual(errors,[]);
  assert.deepEqual(failures,[]);
} finally {
  await browser.close();
}
