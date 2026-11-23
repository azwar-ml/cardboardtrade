import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {resolve} from "node:path";
import Database from "better-sqlite3";
import {chromium} from "playwright";

const base="http://localhost:3000";
const file=resolve("data/trade.db");
const sha=value=>createHash("sha256").update(value).digest("hex");
assert.equal((await (await fetch("http://127.0.0.1:8000/health")).json()).database_fingerprint,
  sha(file.replaceAll("\\","/").toLowerCase()));
const db=new Database(file,{readonly:true,fileMustExist:true});
const session=db.prepare(`SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id
  WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1`).get(new Date().toISOString());
assert.ok(session);
const importId="c0fd14cd52374779ab4c67a8c81d2252";
const rfqId="RFQ-C2179FF17A024C92";
const capture=()=>["catalog_jobs","catalog_rows","catalog_products","qualification_jobs","buyer_rfqs","buyer_rfq_workflow"].map(
  table=>sha(JSON.stringify(db.prepare("SELECT * FROM "+table+" ORDER BY rowid").all())));
const before=capture();
const browser=await chromium.launch();
try {
  const context=await browser.newContext({viewport:{width:1440,height:950}});
  await context.addCookies([{name:"cp_session",value:session.token,url:base,httpOnly:true}]);
  await context.route("**/api/console/**",route=>route.request().method()==="GET"?route.continue():route.abort());
  const page=await context.newPage();
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  async function get(path){
    const response=await context.request.get(base+"/api/console/"+path);
    assert.equal(response.status(),200,path);
    return response;
  }
  const job=await (await get("catalog/imports/"+importId)).json();
  assert.equal(job.supplier,"Packages Convertors");
  assert.equal(job.qualification_count,0);
  const workbook=await (await get("catalog/imports/"+importId+"/source")).body();
  assert.equal(sha(workbook),job.fingerprint);
  assert.equal(workbook.length,55859);
  const primary=await (await get("catalog/rows?job="+importId+"&q=P031")).json();
  assert.equal(primary.rows[0].raw.ID,"P031");
  const benchmark=await (await get("catalog/rows?job="+importId+"&q=RFQ042")).json();
  assert.ok(benchmark.rows[0].errors.some(error=>error.includes("Buyer RFQ benchmark")));
  assert.ok(benchmark.rows[0].errors.some(error=>error.includes("Source supplier differs")));
  await page.goto(base+"/console/admin/agents/supplier-catalog");
  await page.getByRole("tab",{name:"Catalog Imports",exact:true}).click();
  await page.getByRole("button",{name:job.name,exact:true}).click();
  const details=page.getByRole("dialog",{name:"Import details"});
  await details.getByText(/0 linked identity evaluations/).waitFor();
  await details.getByRole("link",{name:"Download original file"}).waitFor();
  await page.screenshot({path:"../.tmp/normal-pending-catalog-review.png",fullPage:true});
  await details.getByRole("link",{name:"Open supplier qualification"}).click();
  await page.waitForURL("**/supplier-qualification");
  const evaluations=await (await get("qualification/jobs")).json();
  assert.equal(evaluations.items.length,17);
  assert.ok(evaluations.items.every(item=>item.review_status==="Pending Admin Review"));
  await page.getByRole("button",{name:"Corruboard Industries",exact:true}).first().click();
  const review=page.getByRole("dialog",{name:"Supplier evaluation details"});
  await review.getByLabel("Review note",{exact:true}).waitFor();
  await review.getByRole("button",{name:"Documents Requested",exact:true}).waitFor();
  await page.screenshot({path:"../.tmp/normal-supplier-evaluation-review.png",fullPage:true});
  await page.goto(base+"/console/admin/agents/supplier-catalog");
  await page.getByRole("tab",{name:"Product Review",exact:true}).click();
  await page.getByLabel("Search products").fill("RFQ042");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  await page.getByText(/Buyer RFQ benchmark values are not supplier offer evidence/).first().waitFor();
  const rfq=await (await get("buyer-rfq/rfqs/"+rfqId)).json();
  assert.equal(rfq.workflow.state,"Closed");
  assert.equal(rfq.extractions.length,0);
  await page.goto(base+"/console/admin/agents/buyer-rfq");
  await page.getByRole("button",{name:"RFQ Inbox",exact:true}).click();
  await page.getByRole("button",{name:new RegExp(rfqId)}).click();
  await page.getByRole("button",{name:"Upload & Processing",exact:true}).click();
  await page.getByText(/This RFQ is closed/).waitFor();
  assert.equal(await page.getByLabel("RFQ document").isDisabled(),true);
  await page.screenshot({path:"../.tmp/normal-closed-rfq-review.png",fullPage:true});
  assert.deepEqual(capture(),before);
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({catalog:job.id,sha256:job.fingerprint,rows:job.parsed_count,
    qualifications:evaluations.items.length,rfq:rfqId,state:rfq.workflow.state,protectedRecordsUnchanged:true}));
} finally {
  await browser.close();
  db.close();
}
