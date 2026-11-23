import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {resolve} from "node:path";
import Database from "better-sqlite3";
import {chromium} from "playwright";

const base = "http://localhost:3000";
const filename = resolve("data/trade.db");
const db = new Database(filename,{readonly:true,fileMustExist:true});
const fingerprint = createHash("sha256").update(filename.replaceAll("\\","/").toLowerCase()).digest("hex");
assert.equal((await (await fetch("http://127.0.0.1:8000/health")).json()).database_fingerprint,fingerprint);
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
assert.ok(session,"An active Admin session is required");
const original = db.prepare("SELECT * FROM stock_messages WHERE id=1").get();
assert.equal(original.status,"Quarantined");
assert.equal(db.prepare("SELECT count(*) AS total FROM stock_policies WHERE enabled=1").get().total,0);

const browser = await chromium.launch();
try {
  const context = await browser.newContext({viewport:{width:1440,height:950}});
  await context.addCookies([{name:"cp_session",value:session.token,url:base,httpOnly:true}]);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",message=>{if(message.type()==="error")errors.push(message.text());});
  assert.equal((await page.goto(base+"/console/admin/agents/supplier-stock")).status(),200);
  await page.getByText("Setup Required",{exact:true}).waitFor();
  for(const value of ["Implemented · local email","Local email testing","Monitoring not configured"])
    assert.equal(await page.getByText(value,{exact:true}).count(),0);
  const response = await context.request.get(base+"/api/console/stock/summary");
  assert.equal(response.status(),200);
  const summary = await response.json();
  const checks = [
    ["Monitored suppliers","monitored_suppliers","SELECT count(*) AS total FROM stock_policies WHERE enabled=1"],
    ["Active stock requests","active_requests","SELECT count(*) AS total FROM stock_requests WHERE status NOT IN ('Closed','Completed','Cancelled','Declined')"],
    ["Trusted replies received","received_replies","SELECT count(*) AS total FROM stock_messages WHERE direction='incoming' AND simulated=0 AND request_id IS NOT NULL AND status<>'Quarantined'"],
    ["Pending inventory reviews","pending_changes","SELECT count(*) AS total FROM stock_proposals WHERE status='Pending'"],
    ["Failed processing jobs","failed_jobs","SELECT count(*) AS total FROM stock_jobs WHERE status='Failed'"],
  ];
  for(const [label,key,sql] of checks){
    assert.equal(summary.counts[key],db.prepare(sql).get().total);
    const tile = page.getByText(label,{exact:true}).locator("..");
    assert.equal(await tile.locator("p").first().textContent(),String(summary.counts[key]));
  }
  const freshness = db.prepare(`SELECT f.freshness,count(*) AS total
    FROM stock_inventory_freshness f JOIN stock_watch w ON w.id=f.watch_id
    JOIN stock_messages m ON m.id=w.source_message_id
    WHERE w.last_confirmed_at IS NOT NULL AND m.direction='incoming' AND m.simulated=0
      AND m.request_id IS NOT NULL AND m.status<>'Quarantined' GROUP BY f.freshness`).all();
  assert.deepEqual(summary.freshness,Object.fromEntries(freshness.map(row=>[row.freshness,row.total])));
  assert.equal(summary.monitoring.last_cycle_at,null);
  assert.equal(summary.monitoring.next_cycle_at,null);
  await page.getByText("Inbound email quarantined",{exact:true}).waitFor();
  const button = name=>page.getByRole("button",{name,exact:true});
  const before = db.prepare("SELECT count(*) AS total FROM stock_audit").get().total;
  await button("Run monitoring cycle").click();
  await page.getByRole("status").filter({hasText:"No eligible suppliers"}).waitFor();
  assert.equal(db.prepare("SELECT count(*) AS total FROM stock_audit").get().total,before);
  await page.screenshot({path:"../.tmp/normal-stock-overview-desktop.png",fullPage:true});
  await button("Manage suppliers").click();
  await page.getByRole("tabpanel",{name:"Suppliers"}).waitFor();
  await page.getByRole("tab",{name:"Supplier Inbox",exact:true}).click();
  await page.getByRole("cell",{name:/Cardboard Package - Inbound Webhook Test/}).waitFor();
  await page.getByText("No matched contact · 0 attachments",{exact:true}).waitFor();
  await page.screenshot({path:"../.tmp/normal-stock-inbox.png",fullPage:true});
  await button("Open message").click();
  const dialog = page.getByRole("dialog",{name:"Supplier conversation"});
  await dialog.getByText("Ambiguous thread, unauthenticated or unknown sender",{exact:true}).waitFor();
  await dialog.getByText("Processing history",{exact:true}).click();
  await dialog.getByText(/Authenticated inbound/).waitFor();
  await button("Close conversation").click();
  await page.getByRole("tab",{name:"Inventory Changes",exact:true}).click();
  await page.getByText(/No inventory proposals/).waitFor();
  assert.equal(db.prepare("SELECT count(*) AS total FROM stock_proposals").get().total,0);
  await page.setViewportSize({width:390,height:844});
  await page.getByRole("tab",{name:"Overview",exact:true}).click();
  await page.getByRole("heading",{name:"Monitoring cycles",exact:true}).waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:"../.tmp/normal-stock-overview-mobile.png",fullPage:true});
  assert.deepEqual(db.prepare("SELECT * FROM stock_messages WHERE id=1").get(),original);
  assert.deepEqual(db.prepare("SELECT enabled,interval_seconds FROM discovery_schedule").get(),{enabled:1,interval_seconds:172800});
  assert.equal(db.prepare("SELECT enabled FROM buyer_discovery_schedule").get().enabled,0);
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({status:summary.status,kpis:Object.fromEntries(checks.map(([label,key])=>[label,summary.counts[key]])),monitoring:summary.monitoring}));
} finally {
  await browser.close();
  db.close();
}
