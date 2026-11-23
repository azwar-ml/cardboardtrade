import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import {resolve} from "node:path";
import Database from "better-sqlite3";
import {chromium} from "playwright";

const base = "http://localhost:3000";
const backend = "http://127.0.0.1:8000";
const subject = "[TEST] Cardboard Package attachment verification";
const folder = resolve("../.tmp");
const names = ["Cardboard Attachment Test.pdf","Cardboard Attachment Test.xlsx"];
const paths = names.map(name=>resolve(folder,name));
const hash = data=>createHash("sha256").update(data).digest("hex");
const original = await Promise.all(paths.map(path=>readFile(path)));
const database = resolve("data/trade.db");
const health = await (await fetch(backend+"/health")).json();
assert.equal(health.database_fingerprint,hash(database.replaceAll("\\","/").toLowerCase()));
const runtime = await (await fetch(backend+"/runtime/email-operations")).json();
assert.equal(runtime.contract,3);
assert.equal(runtime.recovery_mode,true);
const db = new Database(database,{readonly:true,fileMustExist:true});
const session = db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
assert.ok(session,"An active normal Admin session is required");
const inbound = db.prepare("SELECT * FROM stock_messages WHERE id=1").get();
assert.equal(inbound.status,"Quarantined");
const existing = db.prepare("SELECT id FROM email_drafts WHERE subject=?").get(subject);
assert.ok(!existing || process.argv.includes("--resume"),"Acceptance draft exists. Use --resume to avoid creating a duplicate.");

const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({viewport:{width:1440,height:950}});
  await ctx.addCookies([{name:"cp_session",value:session.token,url:base,httpOnly:true}]);
  await ctx.route("**/approvals",route=>{
    const req = route.request();
    return req.method()==="POST" && req.postDataJSON().action==="send" ? route.abort() : route.continue();
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror",error=>errors.push(error.message));
  const button = name=>page.getByRole("button",{name,exact:true});
  assert.equal((await page.goto(base+"/console/admin/agents")).status(),200);
  await page.getByText("Supplier (4)",{exact:true}).waitFor();
  for (const label of ["Buyer (4)","Operations (2)"]) assert.equal(await page.getByText(label,{exact:true}).count(),1);
  for (const label of ["Workflow monitor","Check eligible workflows","Open RFQ Triage","Review intent results"])
    assert.equal(await page.getByText(label,{exact:true}).count(),0);
  await page.screenshot({path:resolve(folder,"normal-agents-without-workflow-monitor.png"),fullPage:true});
  assert.equal((await page.goto(base+"/console/admin/email-operations")).status(),200);
  await page.getByText("Ambiguous thread, unauthenticated or unknown sender",{exact:true}).waitFor();
  const open = async()=>{
    await button("Drafts").click();
    await page.getByText(subject,{exact:false}).locator("..").getByRole("button",{name:"Open draft"}).click();
    await page.getByLabel("Message body").waitFor();
  };
  if (!existing) {
    await button("Compose").click();
    await page.getByLabel("To",{exact:true}).fill("azwarwaqar@gmail.com");
    await page.getByLabel("Subject",{exact:true}).fill(subject);
    await page.getByLabel("Message body").fill("This controlled test verifies Cardboard Package email attachment integrity. No action is required.");
    await page.getByLabel("Attach Files").setInputFiles(paths);
    await button("Save Draft").click();
    await page.getByRole("status").filter({hasText:/saved · Revision 2/}).waitFor();
    await page.reload();
  }
  await open();
  const id = db.prepare("SELECT id FROM email_drafts WHERE subject=?").get(subject).id;
  const download = async(index)=>{
    const ready = page.waitForEvent("download");
    await page.getByRole("link",{name:names[index],exact:true}).click();
    const saved = await ready;
    assert.equal(saved.suggestedFilename(),names[index]);
    assert.equal(hash(await readFile(await saved.path())),hash(original[index]));
  };
  for (const index of [0,1]) await download(index);
  const approve = async()=>{
    await button("Request Approval").click();
    await page.locator("summary").filter({hasText:/^Pending Approval/}).click();
    await button("Approve").click();
    await page.getByRole("status").filter({hasText:/^Approved$/}).waitFor();
  };
  if (!existing) {
    await approve();
    await page.getByLabel("Replace "+names[0],{exact:true}).setInputFiles(paths[0]);
    await page.getByRole("heading",{name:/Revision 3/}).waitFor();
    await button("View Approval History").click();
    await page.locator("summary").filter({hasText:/^Approval Invalidated/}).waitFor();
    await page.getByRole("button",{name:"Remove "+names[1],exact:true}).click();
    await page.getByRole("heading",{name:/Revision 4/}).waitFor();
    await page.getByLabel("Attach Files").setInputFiles(paths[1]);
    await button("Save Draft").click();
    await page.getByRole("status").filter({hasText:/saved · Revision 5/}).waitFor();
    await button("View Revisions").click();
    await page.getByText(/Revision 3 · Attachment replaced/).waitFor();
    await page.getByText(/Revision 4 · Attachment removed/).waitFor();
    for (const index of [0,1]) await download(index);
    await page.screenshot({path:resolve(folder,"normal-attachment-revisions.png"),fullPage:true});
    await approve();
  }
  if (!(await button("Send Now").isVisible())) await page.locator("summary").filter({hasText:/^Approved/}).click();
  await button("Send Now").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("heading",{name:"Confirm live send"}).waitFor();
  for (const name of names) await dialog.getByText(new RegExp(name)).waitFor();
  await dialog.getByText("TO · azwarwaqar@gmail.com",{exact:true}).waitFor();
  await page.screenshot({path:resolve(folder,"normal-attachment-send-confirmation.png"),fullPage:true});
  const attachments = db.prepare("SELECT id,filename,size,content_hash FROM email_draft_attachments WHERE message_id=?").all(id);
  for(const [index,name] of names.entries()) assert.equal(attachments.find(a=>a.filename===name)?.content_hash,hash(original[index]));
  assert.deepEqual(db.prepare("SELECT * FROM stock_messages WHERE id=1").get(),inbound);
  assert.equal(db.prepare(`SELECT count(*) AS total FROM email_send_attempts s
    JOIN email_approvals a ON a.id=s.approval_id WHERE a.draft_id=?`).get(id).total,0);
  assert.deepEqual(errors,[]);
  const approval = db.prepare("SELECT id,revision,status FROM email_approvals WHERE draft_id=? ORDER BY id DESC LIMIT 1").get(id);
  assert.equal(approval.status,"Approved");
  console.log(JSON.stringify({draft:id,approval,attachments},null,2));
} finally {
  await browser.close();
  db.close();
}
