"use client";

import { useEffect, useState } from "react";
import { apiJson, postInit } from "@/lib/trade/client-api";
import { Panel } from "./ui";

const kinds = ["to", "cc", "bcc"] as const;
type Kind = typeof kinds[number];
type Attachment = {id:number; filename:string; size:number; content_hash:string};
type Draft = { id: number; subject: string; body_text: string; sender: string; status: string; revision: number; attachments:Attachment[];
  body_html: string | null; related_business_entity: string | null;
  recipients: { recipient_type: Kind; email_address: string; display_name?: string | null }[];
  created_at?:string; updated_at?:string; recipient_summary?:string; attachment_count?:number; approval_status?:string };
type Revision = { revision_number: number; action: string; edited_by: number; created_at: string; snapshot: Draft };
type SupplierAccess = {ref:string;type:string;purpose:string;recipient:string;supplier:string|null;status:string;created_at:string;expires_at:string;provider_reference:boolean};
type Approval = {id:number; draft_id:number; revision:number; status:string; snapshot:Draft;
  reviewed_by:number|null; reviewed_at:string|null; requested_at:string; reason:string|null; provider_id:string|null;
  submitted_at:string|null; error:string|null; delivery:{id:string;kind:string;status:string;created_at:string}|null;
  audit:{id:number;actor:number;action:string;created_at:string}[]};

async function api<T>(path = "", body?: object): Promise<T> {
  return apiJson<T>("/api/console/stock/drafts" + path, body ? postInit(body) : {}, 30000);
}

export default function EmailDrafts({initialTab = "Overview", showNavigation = true}: {initialTab?: string; showNavigation?: boolean}) {
  const normalizedInitialTab = initialTab === "Sent" ? "Outbox" : initialTab;
  const [tab, setTab] = useState(normalizedInitialTab);
  const [sender, setSender] = useState("");
  const [rows, setRows] = useState<Draft[]>([]);
  const [draft, setDraft] = useState<Draft>();
  const [files, setFiles] = useState<File[]>([]);
  const [history, setHistory] = useState<Revision[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [subject, setSubject] = useState("");
  const [quoteEvaluation, setQuoteEvaluation] = useState("");
  const [body, setBody] = useState("");
  const [addresses, setAddresses] = useState({to: "", cc: "", bcc: ""});
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [confirm, setConfirm] = useState<Approval>();
  const [preview, setPreview] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [outbox, setOutbox] = useState<{rows:Approval[];more:boolean;supplier_access?:SupplierAccess[]}>({rows:[],more:false});
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const allowedFiles = ".pdf,.xlsx,.xls,.csv,.docx,.txt,.png,.jpg,.jpeg";

  async function upload(record:Draft, selected:File[], replace?:number) {
    const form = new FormData();
    selected.forEach(file=>form.append("files",file));
    const query = new URLSearchParams({revision:String(record.revision)});
    if (replace !== undefined) query.set("replace_id",String(replace));
    return api<Draft>(`/${record.id}/attachments?${query}`,form);
  }

  function recordFiles(record:Draft) {
    setDraft(record);
    setHistory([]);
    setApprovals([]);
    setConfirm(undefined);
  }

  async function loadOutbox(number = 1) {
    setOutbox(await api("/outbox/list?" + new URLSearchParams({q:query,status:filter,page:String(number)})));
    setPage(number);
  }

  async function loadApprovals(id:number) {
    setApprovals(await api<Approval[]>(`/${id}/approvals`));
  }

  async function change(action:string, approval?:Approval, reason = "") {
    if (!draft) return;
    const result = await api<Approval>(`/${draft.id}/approvals`, {
      action, revision:draft.revision, approval_id:approval?.id, reason,
      confirmation:action === "send" ? "SEND LIVE" : "",
    });
    setConfirm(undefined);
    await loadApprovals(draft.id);
    setNotice(result.status + (result.provider_id ? ` · Resend ID ${result.provider_id}` : ""));
  }

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try { await work(); }
    catch (e) { setError(e instanceof Error ? e.message : "Draft request failed"); }
    finally { setBusy(false); }
  }

  async function load() {
    const data = await api<{sender: string; rows: Draft[]}>();
    setRows(data.rows);
    setSender(data.sender);
  }

  useEffect(() => {
    void run(async () => {
      if (normalizedInitialTab === "Drafts" || normalizedInitialTab === "Compose") await load();
      if (normalizedInitialTab === "Outbox") {
        const sent = initialTab === "Sent" ? "Provider Accepted" : "";
        setFilter(sent);
        setOutbox(await api("/outbox/list?" + new URLSearchParams({q:"",status:sent,page:"1"})));
      }
    });
    // This workspace is remounted when its parent tab changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const warn = (event:BeforeUnloadEvent) => { if (dirty) event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function open(record?: Draft) {
    setDraft(record);
    setFiles([]);
    setSender(record?.sender ?? sender);
    setSubject(record?.subject ?? "");
    setQuoteEvaluation(record?.related_business_entity?.startsWith("quote:") ? record.related_business_entity.slice(6) : "");
    setBody(record?.body_text ?? "");
    setAddresses(Object.fromEntries(kinds.map(kind => [kind, record?.recipients
      .filter(r => r.recipient_type === kind).map(r => r.email_address).join(", ") ?? ""])) as Record<Kind, string>);
    setHistory([]);
    setApprovals([]);
    setPreview(false);
    setDirty(false);
    setTab("Compose");
  }

  return <section className="my-5" aria-label="Draft workspace">
    {showNavigation && <nav className="mb-4 flex flex-wrap gap-2" aria-label="Draft navigation">
      {["Overview", "Compose", "Drafts", "Outbox"].map(name => <button key={name} type="button" disabled={busy}
        aria-pressed={tab === name} className={tab === name ? "btn btn-ink" : "btn btn-line"}
        onClick={() => void run(async () => {
          if (name === "Outbox") await loadOutbox();
          if (name === "Drafts" || name === "Compose") await load();
          if (name === "Compose") open(); else setTab(name);
        })}>{name}</button>)}
    </nav>}
    {error && <p role="alert" className="mb-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {notice && <p role="status" className="mb-3 text-sm">{notice}</p>}
    {tab === "Drafts" && <Panel className="p-5">
      <h2 className="mb-3 font-semibold">Drafts</h2>
      {!rows.length && <p className="text-sm text-stone">No drafts have been saved.</p>}
      {rows.map(row => <div key={row.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line py-3">
        <div className="min-w-0 text-sm"><p className="break-all font-medium">Draft #{row.id} · {row.subject || "(No subject)"}</p><p className="mt-1 break-all text-xs text-stone">{row.sender} → {row.recipient_summary||"No recipients"}</p><p className="mt-1 text-xs text-stone">{row.status} · {row.approval_status} · Revision {row.revision} · {row.attachment_count??0} attachments · Updated {row.updated_at?new Date(row.updated_at).toLocaleString():"Unknown"}</p></div>
        <button className="btn btn-line" disabled={busy} onClick={() => void run(async () => {
          open(await api<Draft>(`/${row.id}`)); await loadApprovals(row.id);
        })}>Open draft</button>
      </div>)}
    </Panel>}
    {tab === "Compose" && <Panel className="p-5">
      <h2 className="mb-3 font-semibold">{draft ? `${draft.status} #${draft.id} · Revision ${draft.revision}` : "Compose email"}</h2>
      <form onSubmit={e => {
        e.preventDefault();
        void run(async () => {
          const recipients = kinds.flatMap(kind => addresses[kind].split(",").map(value => value.trim()).filter(Boolean)
            .map(value => ({recipient_type: kind, email_address: value, display_name: draft?.recipients.find(r =>
              r.recipient_type === kind && r.email_address === value.toLowerCase())?.display_name ?? null})));
          const saved = await api<Draft>(draft ? `/${draft.id}` : "", {
            sender, subject, body_text: body, recipients, body_html: draft?.body_html ?? null,
            related_business_entity: quoteEvaluation ? `quote:${quoteEvaluation}` : draft?.related_business_entity ?? null,
            ...(draft ? {revision: draft.revision} : {}),
          });
          setDraft(saved);
          const complete = files.length ? await upload(saved,files) : saved;
          open(complete);
          await loadApprovals(complete.id);
          setNotice(`Draft #${complete.id} saved · Revision ${complete.revision}`);
        });
      }}>
        <fieldset disabled={busy || draft?.status === "Discarded"} className="grid gap-3">
          <label>Pricing evaluation ID for commercial quotes
            <input className="field mt-1" type="number" min="1" value={quoteEvaluation} onChange={event => {setQuoteEvaluation(event.target.value);setDirty(true)}} />
          </label>
          <label>From<select className="field mt-1" value={sender} onChange={e => {setSender(e.target.value);setDirty(true)}}><option>{sender}</option></select></label>
          {kinds.map(kind => <label key={kind}>{kind === "to" ? "To" : kind.toUpperCase()}
            <input className="field mt-1" placeholder="Comma-separated addresses" value={addresses[kind]} onChange={e => {setAddresses({...addresses, [kind]: e.target.value});setDirty(true)}}/>
          </label>)}
          <label>Subject<input className="field mt-1" maxLength={300} value={subject} onChange={e => {setSubject(e.target.value);setDirty(true)}}/></label>
          <label>Message body<textarea className="field mt-1 !min-h-36" maxLength={50000} value={body} onChange={e => {setBody(e.target.value);setDirty(true)}}/></label>
          <label>Attach Files<input key={draft?.id ?? "new"} className="field mt-1" type="file" multiple accept={allowedFiles}
            onChange={e=>{setFiles(Array.from(e.target.files ?? []));setDirty(true);e.target.value="";}}/></label>
          <p className="text-sm text-stone">Up to 10 files, 5 MiB each and 15 MiB total. Selected files upload when you save.</p>
          {files.map((file,index)=><p className="break-all text-sm" key={index}>{file.name} · {file.size} bytes · {busy?"Saving / uploading":"Ready to upload"}</p>)}
          <div className="flex flex-wrap gap-2"><button className="btn btn-ink">Save Draft</button><button type="button" className="btn btn-line" onClick={()=>setPreview(!preview)}>Preview</button></div>
        </fieldset>
      </form>
      {preview && <section aria-label="Email preview" className="mt-4 rounded border border-line bg-white p-4"><p className="text-xs text-stone">From {sender}</p><p className="mt-1 text-xs text-stone">To {addresses.to||"No recipient"}</p><h3 className="mt-3 font-semibold">{subject||"(No subject)"}</h3><pre className="mt-3 whitespace-pre-wrap break-words font-sans text-sm">{body||"No message body."}</pre></section>}
      {draft?.attachments?.map(file=><div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-sm" key={file.id}>
        <a className="break-all underline" href={`/api/console/stock/drafts/${draft.id}/attachments/${file.id}`}>{file.filename}</a>
        <span>{file.size} bytes · Uploaded</span>
        {draft.status === "Draft" && <><label className="btn btn-line">
          Replace <input className="sr-only" aria-label={`Replace ${file.filename}`} type="file" accept={allowedFiles} disabled={busy} onChange={e=>{
            const replacement = e.target.files?.[0];
            e.target.value="";
            if (replacement) void run(async()=>recordFiles(await upload(draft,[replacement],file.id)));
          }}/>
        </label><button type="button" className="btn btn-line" disabled={busy} aria-label={`Remove ${file.filename}`}
          onClick={()=>void run(async()=>recordFiles(await api(`/${draft.id}/attachments/${file.id}/remove`,{revision:draft.revision})))}>Remove</button></>}
      </div>)}
      {draft && <div className="mt-4 flex flex-wrap gap-2">
        <button className="btn btn-line" disabled={busy} onClick={() => void run(async () => setHistory(await api<Revision[]>(`/${draft.id}/revisions`)))}>View Revisions</button>
        <button className="btn btn-line" disabled={busy} onClick={() => void run(async () => {const copy=await api<Draft>(`/${draft.id}/duplicate`,{revision:draft.revision});open(copy);setNotice(`Draft duplicated as #${copy.id}`);})}>Duplicate Draft</button>
        {draft.status === "Draft" && <button className="btn btn-line" disabled={busy} onClick={() => {
          if (window.confirm("Discard this draft? Its revision history will be retained.")) void run(async () => {
            open(await api<Draft>(`/${draft.id}/discard`, {revision: draft.revision}));
            setNotice("Draft discarded");
          });
        }}>Discard Draft</button>}
        {draft.status === "Draft" && !approvals.some(a => !["Rejected","Approval Invalidated","Cancelled"].includes(a.status)) &&
          <button className="btn btn-line" disabled={busy || files.length > 0} onClick={() => void run(() => change("request"))}>Request Approval</button>}
        <button className="btn btn-line" disabled={busy} onClick={() => void run(() => loadApprovals(draft.id))}>View Approval History</button>
      </div>}
      {approvals.map(a => <details key={a.id} className="mt-3 rounded border border-line p-3">
        <summary>{a.status} · Revision {a.revision}</summary>
        <ApprovalDetail approval={a}/>
        {a.status === "Pending Approval" && <div className="flex flex-wrap gap-2">
          <button className="btn btn-line" disabled={busy} onClick={() => void run(() => change("approve",a))}>Approve</button>
          <button className="btn btn-line" disabled={busy} onClick={() => {
            const reason = window.prompt("Rejection reason");
            if (reason?.trim()) void run(() => change("reject",a,reason));
          }}>Reject</button>
        </div>}
        {a.status === "Approved" && <button className="btn btn-ink" disabled={busy} onClick={() => setConfirm(a)}>Send Now</button>}
      </details>)}
      {history.map(revision => <details key={revision.revision_number} className="mt-3 rounded border border-line p-3">
        <summary>Revision {revision.revision_number} · {revision.action} · Admin #{revision.edited_by} · {new Date(revision.created_at).toLocaleString()}</summary>
        <p>{revision.snapshot.subject}</p>
        <pre className="whitespace-pre-wrap break-words">{revision.snapshot.body_text}</pre>
        <AttachmentManifest files={revision.snapshot.attachments}/>
      </details>)}
    </Panel>}
    {confirm && <dialog open className="fixed inset-0 z-50 m-auto max-h-[90vh] w-[min(94vw,42rem)] overflow-auto rounded border border-line bg-paper p-5 shadow-xl">
      <h2 className="font-semibold">Confirm live send</h2>
      <ApprovalDetail approval={confirm}/>
      <p className="text-sm">Confirm submission of approved revision {confirm.revision} to Resend.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn btn-line" disabled={busy} onClick={() => setConfirm(undefined)}>Cancel</button>
        <button className="btn btn-ink" disabled={busy} onClick={() => void run(() => change("send",confirm))}>Confirm Send</button>
      </div>
      {error && <p role="alert">{error}</p>}
    </dialog>}
    {tab === "Outbox" && <Panel className="p-5">
      <h2 className="font-semibold">{initialTab === "Sent" ? "Sent messages" : "Outbox"}</h2>
      <form className="my-3 flex flex-wrap gap-2" onSubmit={e => {e.preventDefault(); void run(() => loadOutbox());}}>
        <input className="field" aria-label="Search outbox" value={query} onChange={e => setQuery(e.target.value)}/>
        <select className="field" aria-label="Submission status" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">All submission states</option>
          {["Pending Approval","Approved","Rejected","Sending","Provider Accepted","Failed","Submission Outcome Unknown"].map(state => <option key={state}>{state}</option>)}
        </select>
        <button className="btn btn-line" disabled={busy}>Search / Refresh</button>
      </form>
      {!outbox.rows.length && !outbox.supplier_access?.length && <p>No matching submission attempts.</p>}
      {!!outbox.supplier_access?.length && <div className="mt-3 overflow-x-auto"><h3 className="text-sm font-medium">Supplier access emails</h3>
        <table className="mt-2 w-full text-left text-sm"><thead><tr><th>Type</th><th>Recipient</th><th>Supplier</th><th>Status</th><th>Created</th><th>Provider reference</th></tr></thead><tbody>
        {outbox.supplier_access.map(item => <tr key={item.ref}><td>{item.type} · {item.purpose}</td><td>{item.recipient}</td><td>{item.supplier ?? "—"}</td><td>{item.status}</td><td>{item.created_at}</td><td>{item.provider_reference ? "Yes" : "No"}</td></tr>)}
        </tbody></table></div>}
      {outbox.rows.map(a => <details key={a.id} className="mt-3 rounded border border-line p-3">
        <summary>Draft #{a.draft_id} · {a.snapshot.subject} · {a.status}</summary><ApprovalDetail approval={a}/>
      </details>)}
      <div className="mt-3 flex gap-2">
        <button className="btn btn-line" disabled={busy || page === 1} onClick={() => void run(() => loadOutbox(page-1))}>Previous</button>
        <button className="btn btn-line" disabled={busy || !outbox.more} onClick={() => void run(() => loadOutbox(page+1))}>Next</button>
      </div>
    </Panel>}
  </section>;
}

function ApprovalDetail({approval:a}:{approval:Approval}) {
  return <div className="my-3 space-y-2 break-words text-sm">
    <p>From {a.snapshot.sender}</p>
    {kinds.map(kind => <p key={kind}>{kind.toUpperCase()} · {a.snapshot.recipients.filter(r => r.recipient_type === kind).map(r => r.email_address).join(", ") || "—"}</p>)}
    <p>{a.snapshot.subject}</p><pre className="whitespace-pre-wrap break-words">{a.snapshot.body_text}</pre>
    <p>Attachments {a.snapshot.attachments.length} · Revision {a.revision}</p>
    <AttachmentManifest files={a.snapshot.attachments}/>
    {a.reviewed_by !== null && <p>Reviewed by Admin #{a.reviewed_by} · {a.reviewed_at}</p>}
    {a.reason && <p>{a.reason}</p>}
    {a.submitted_at && <p>Submitted {a.submitted_at} · {a.delivery?.status ?? "Delivery unconfirmed"}</p>}
    {a.delivery && <p>Signed provider event {a.delivery.kind} · Received {a.delivery.created_at}</p>}
    {a.provider_id && <p>Resend ID {a.provider_id}</p>}
    {a.error && <p role="alert">{a.error}</p>}
    <ul>{a.audit.map(event => <li key={event.id}>{event.created_at} · Admin #{event.actor} · {event.action}</li>)}</ul>
  </div>;
}

function AttachmentManifest({files}:{files:Attachment[]}) {
  return <ul>{files.map(file=><li className="break-all" key={file.id}>{file.filename} · {file.size} bytes</li>)}</ul>;
}
