import Database from 'better-sqlite3';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const db=new Database('.qa-intent-stage4/trade.db',{readonly:true}),output='../deliverables/buyer-agents/intent-qa-restart.json';
const tables=['buyer_intent_jobs','buyer_intent_assessments','buyer_intent_reviews','buyer_intent_changes','buyer_intent_followups','buyer_intent_settings','buyer_intent_scan_cursor','buyer_intent_source_versions'];
const state=Object.fromEntries(tables.map(t=>[t,{count:db.prepare('SELECT count(*) n FROM '+t).get().n,hash:createHash('sha256').update(JSON.stringify(db.prepare('SELECT * FROM '+t+' ORDER BY rowid').all())).digest('hex')}]));
if(process.argv.includes('--snapshot')){fs.writeFileSync(output,JSON.stringify({before:state},null,2));console.log('Captured isolated QA state before backend restart');}
else{
 const record=JSON.parse(fs.readFileSync(output,'utf8'));assert.deepEqual(state,record.before);
 const response=await fetch('http://127.0.0.1:3029/api/console/buyer-intent/summary',{headers:{cookie:'cp_session=intent-qa-admin'}});assert.equal(response.status,200);const data=await response.json();assert.equal(data.total_processed,state.buyer_intent_assessments.count);
 fs.writeFileSync(output,JSON.stringify({...record,after:state,persisted:true,backend_summary:data},null,2));console.log('PASS isolated QA real process restart: jobs, immutable assessments, reviews, changes, followups, settings and cursors persisted');
}
db.close();
