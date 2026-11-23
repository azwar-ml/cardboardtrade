// Leave the isolated, authenticated QA UI open for the user's own inspection.
import Database from 'better-sqlite3';
import {chromium} from 'playwright';
const db=new Database('.qa-supplier-walkthrough-20261119/trade.db',{readonly:true});
const session=db.prepare("SELECT token FROM sessions JOIN users ON users.id=user_id WHERE role='admin' AND expires_at>? ORDER BY expires_at DESC LIMIT 1").get(new Date().toISOString());db.close();
if(!session)throw new Error('An existing copied Admin session is required');
const browser=await chromium.launch({headless:false});
const context=await browser.newContext({viewport:{width:1440,height:960}});
await context.addCookies([{name:'cp_session',value:session.token,url:'http://localhost:3030',httpOnly:true,sameSite:'Lax'}]);
const page=await context.newPage();
await page.goto('http://localhost:3030/console/admin/agents');
console.log('Isolated QA review window open on localhost:3030; normal environment remains on localhost:3000.');
await new Promise(resolve=>browser.once('disconnected',resolve));
