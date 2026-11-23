"use client";
import Link from "next/link";
import EmailDrafts from "./EmailDrafts";
import { useEffect, useState } from "react";
import { PageHead, Panel, Pill, Stat, fmtDate } from "./ui";

type Message={id:number;subject:string;sender:string;recipient:string;status:string;created_at:string;source_id?:string;quarantine_reason?:string|null;attachments?:{id:number}[]};
type Summary={rows:Message[];counts:Record<string,number>;email:{mode:string;live_ready:boolean;inbound_enabled:boolean;key_configured?:boolean;webhook_configured?:boolean}};
const api=async<T,>(path:string):Promise<T>=>{const r=await fetch("/api/console/stock/"+path,{cache:"no-store"});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Email operations unavailable");return d;};
export default function EmailOperationsDashboard(){
 const [summary,setSummary]=useState<Summary>();const [error,setError]=useState("");
 async function refresh(){try{const result=await api<Summary>("email-overview");setSummary(result);setError("")}catch(e){setSummary(undefined);setError(e instanceof Error?e.message:"Unable to load Email Operations")}}
 useEffect(()=>{void refresh()},[]);
 const c=summary?.counts??{};
 const messages=summary?.rows??[];
 return <article data-testid="email-operations-dashboard"><PageHead title="Email Operations" sub="Resend inbound monitoring, quarantine review and controlled outbound verification."><Link className="btn btn-line !h-10" href="/console/admin/agents/supplier-stock">Open Supplier Stock Monitor</Link><button className="btn btn-ink !h-10" onClick={()=>void refresh()}>Refresh</button></PageHead>
 {error&&<p role="alert" className="mb-5 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
 {!summary && !error && <p role="status">Loading mailbox data…</p>}
 {summary && <><div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-5">{[["Incoming",c.incoming_emails],["Outgoing",c.outgoing_emails],["Delivered",c.delivered],["Quarantined",c.quarantined],["Failed / bounced",c.failed_or_bounced]].map(([label,value])=><Stat key={String(label)} label={String(label)} value={value}/>)}</div>
 <div className="grid gap-5 lg:grid-cols-2"><Panel className="p-5"><h2 className="font-semibold">Integration health</h2><p className="mt-3 text-sm">Inbound webhook: <Pill tone={summary?.email.inbound_enabled?"good":"warn"}>{summary?.email.inbound_enabled?"Enabled":"Not enabled"}</Pill></p><p className="mt-2 text-sm">Webhook signing secret: {summary?.email.webhook_configured?"Configured":"Not configured"} · Resend key: {summary?.email.key_configured?"Configured":"Not configured"}</p><p className="mt-2 text-xs text-stone">Signature verification remains enforced. No credentials are displayed.</p></Panel><Panel className="p-5"><h2 className="font-semibold">Outbound controls</h2><p className="mt-3 text-sm">Live sending <Pill tone={summary.email.live_ready?"good":"warn"}>{summary.email.live_ready?"Available":"Disabled"}</Pill></p><p className="mt-2 text-sm text-stone">A live send requires approval of the exact draft revision and explicit Admin confirmation.</p></Panel></div>
 <Panel className="mt-5 overflow-x-auto"><div className="border-b border-line p-5"><h2 className="font-semibold">Quarantine & Review</h2><p className="mt-1 text-sm text-stone">Stored reasons are shown verbatim. Quarantined messages remain unchanged.</p></div><table className="w-full"><thead><tr><th className="p-4 text-left text-xs">Message</th><th className="p-4 text-left text-xs">Status</th><th className="p-4 text-left text-xs">Reason</th></tr></thead><tbody>{messages.map(m=><tr key={m.id} className="border-t border-line"><td className="p-4 text-sm">#{m.id} · {m.subject}<p className="text-xs text-stone">{m.sender} · {fmtDate(m.created_at)}</p></td><td className="p-4"><Pill tone="warn">{m.status}</Pill></td><td className="p-4 text-sm">{m.quarantine_reason||"No stored reason"}</td></tr>)}</tbody></table>{!messages.length&&<p className="p-6 text-sm text-stone">No quarantined messages.</p>}</Panel>
 </>}
 <EmailDrafts/>
 </article>;
}
