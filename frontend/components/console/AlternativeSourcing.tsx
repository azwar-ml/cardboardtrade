"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Pill, fmtDateTime } from "./ui";

type Gap = { code: string; message: string; job_id: number; evaluated: number | null; compatible: number };
type GapItem = { gap: Gap | null; request: { id: number; status: string } | null };
type Snapshot = Record<string, string | number | null | undefined>;
type Lead = { id: number; company: string; website: string; city: string; country: string; products: string[]; status: string; linked_vendor_id: number | null };
type Detail = {
  id: number; requirement_id: number; status: string; research_state: string; version: number; gap_code: string; snapshot: Snapshot; categories: string[]; close_reason: string | null;
  candidates: { id: number; lead_id: number; note: string; lead?: Lead }[]; events: { id: number; action: string; detail: string; created_at: string }[];
  provider: { configured: boolean; automatic_ready: boolean; errors: string[] }; inventory: { eligible: number; code: string };
  research_scope: { product: string; keywords: string | null; suggested_query: string };
  next_step: { text: string; href: string | null }; transitions: string[]; discovery_link: string;
};
type Row = { id: number; requirement_id: number; status: string; research_state: string; snapshot: Snapshot; candidate_count: number; created_at: string };
type Req = { id: number; buyer_name: string; payload: { product: string; quantity: string; unit: string } };

const btn = "btn btn-line !h-9 !px-3 text-xs";
const panel = "rounded-xl border border-line bg-paper";
async function api<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch("/api/console/buyer-matching/sourcing" + path, { method: body === undefined ? "GET" : "POST", body: body === undefined ? undefined : JSON.stringify(body), headers: body === undefined ? undefined : { "content-type": "application/json" }, cache: "no-store" });
  const d = await r.json();
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail ?? d));
  return d;
}
const tone = (s: string) => (s === "Offers verified" ? "good" : s === "Closed" || s === "Cancelled" ? "muted" : s === "Open" ? "warn" : "info");

export default function AlternativeSourcing({ admin, reqs, focus, onOpenJob }: { admin: boolean; reqs: Req[]; focus?: number; onOpenJob: (jobId: number) => void }) {
  const [gaps, setGaps] = useState<Record<string, GapItem>>({});
  const [rows, setRows] = useState<Row[]>([]);
  const [sel, setSel] = useState<number>();
  const [d, setD] = useState<Detail>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [leads, setLeads] = useState<Lead[] | null>(null);
  const [reason, setReason] = useState("");
  const load = useCallback(async () => {
    const [g, l] = await Promise.all([api<{ items: Record<string, GapItem> }>("/gaps"), api<{ items: Row[] }>("")]);
    setGaps(g.items); setRows(l.items);
  }, []);
  useEffect(() => { void load().catch((e) => setError(String(e))); }, [load]);
  useEffect(() => { if (sel === undefined) { setD(undefined); return; } void api<Detail>("/" + sel).then(setD).catch((e) => setError(String(e))); }, [sel]);
  useEffect(() => { if (focus && gaps[String(focus)]?.request) setSel(gaps[String(focus)].request!.id); }, [focus, gaps]);
  async function act(fn: () => Promise<unknown>, message: string) {
    setBusy(true); setError(""); setNotice("");
    try { const r = await fn(); if (r && typeof r === "object" && "snapshot" in r) setD(r as Detail); await load(); setNotice(message); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  const name = (id: number) => { const r = reqs.find((x) => x.id === id); return r ? `${r.buyer_name} · ${r.payload.product} · ${r.payload.quantity} ${r.payload.unit}` : `Requirement #${id}`; };
  const gapList = Object.entries(gaps).filter(([, v]) => v.gap && !v.request);
  return <div className="space-y-5" data-testid="alternative-sourcing">
    <section className={`${panel} p-5`}>
      <h2 className="font-semibold">Alternative sourcing</h2>
      <p className="mt-2 max-w-3xl text-sm text-stone">When matching finishes with no eligible verified supplier offer, or the saved shortlist does not cover the full quantity, an admin can open a sourcing request. It records what is missing and tracks the search for new suppliers. It never runs research by itself, never contacts anyone, and never invents stock or prices.</p>
      {error && <p role="alert" className="mt-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-3 text-xs text-stone">{notice}</p>}
    </section>
    <section className={panel}>
      <h3 className="border-b border-line p-4 text-sm font-semibold">Requirements with a gap ({gapList.length})</h3>
      {gapList.map(([id, v]) => <div key={id} className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-4 text-sm">
        <div><strong>{name(Number(id))}</strong><p className="mt-1 text-xs text-stone">{v.gap!.message}. Match job #{v.gap!.job_id}: {v.gap!.evaluated ?? 0} offers checked, {v.gap!.compatible} usable.</p></div>
        <div className="flex gap-2"><button className={btn} onClick={() => onOpenJob(v.gap!.job_id)}>View match</button><button className="btn btn-ink !h-9 text-xs" disabled={!admin || busy} title={admin ? "" : "Admin only"} onClick={() => void act(async () => { const r = await api<Detail>("", { requirement_id: Number(id) }); setSel(r.id); return r; }, "Sourcing request created.")}>Create sourcing request</button></div>
      </div>)}
      {!gapList.length && <p className="p-5 text-sm text-stone">No requirement needs a new sourcing request. A gap appears here after a match job finishes with no eligible verified offer, or with an incomplete shortlist.</p>}
    </section>
    <section className={panel}>
      <h3 className="border-b border-line p-4 text-sm font-semibold">Sourcing requests ({rows.length})</h3>
      {rows.map((r) => <button key={r.id} onClick={() => setSel(r.id)} className={`flex w-full flex-wrap items-center justify-between gap-2 border-b border-line p-4 text-left text-sm hover:bg-bone ${sel === r.id ? "bg-bone" : ""}`}>
        <span><strong>#{r.id}</strong> · {r.snapshot.buyer_name} · {r.snapshot.product} · {r.snapshot.quantity} {r.snapshot.unit}</span>
        <span className="flex items-center gap-2"><span className="text-xs text-stone">{r.candidate_count} lead(s)</span><Pill tone={tone(r.status)}>{r.status}</Pill></span>
      </button>)}
      {!rows.length && <p className="p-5 text-sm text-stone">No sourcing requests yet.</p>}
    </section>
    {d && <section className={`${panel} space-y-5 p-5`} data-testid="sourcing-detail">
      <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">Sourcing request #{d.id}</h3><Pill tone={tone(d.status)}>{d.status}</Pill></div>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded border border-line p-4 text-sm"><p className="label-mono text-stone">Missing requirement (snapshot)</p>
          <dl className="mt-2 grid grid-cols-[8rem_1fr] gap-1 text-xs">{[["Buyer", d.snapshot.buyer_name], ["Product", d.snapshot.product], ["Material", d.snapshot.material], ["Grade", d.snapshot.grade], ["GSM", d.snapshot.gsm], ["Dimensions", d.snapshot.dimensions], ["Quantity", `${d.snapshot.quantity ?? ""} ${d.snapshot.unit ?? ""}`], ["Destination", d.snapshot.delivery_location], ["Needed by", d.snapshot.delivery_date], ["Why missing", d.snapshot.missing]].map(([k, v]) => <div key={String(k)} className="contents"><dt className="text-stone">{k}</dt><dd>{v || "Not given"}</dd></div>)}</dl>
        </div>
        <div className="rounded border border-line p-4 text-sm"><p className="label-mono text-stone">Supplier categories to look for</p>
          <div className="mt-2 flex flex-wrap gap-1">{d.categories.map((c) => <Pill key={c}>{c}</Pill>)}</div>
          <p className="mt-2 text-xs text-stone">Suggested from keywords in the product and material. A person should confirm them.</p>
          <p className="label-mono mt-4 text-stone">Supplier Discovery search to run</p>
          <p className="mt-1 text-xs">Product: <strong>{d.research_scope.product || "-"}</strong> · Keywords: <strong>{d.research_scope.keywords || "-"}</strong></p>
        </div>
      </div>
      <div className="rounded border border-line p-4 text-sm" data-testid="research-state">
        <div className="flex flex-wrap items-center gap-2"><p className="label-mono text-stone">Supplier research</p><Pill tone={d.research_state.startsWith("Blocked") ? "bad" : d.research_state.startsWith("Queued") ? "info" : "muted"}>{d.research_state}</Pill></div>
        <p className="mt-2">{d.next_step.text}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {d.next_step.href && <Link className="btn btn-line !h-9 text-xs" href={d.next_step.href}>Open next step</Link>}
          <Link className={btn} href={d.discovery_link}>Supplier Discovery</Link>
          <button className="btn btn-ink !h-9 text-xs" disabled={!admin || busy || !["Open", "Research queued", "Candidates found"].includes(d.status)} onClick={() => void act(() => api<Detail>(`/${d.id}/queue-research`, { version: d.version }), "Research request recorded. Nothing was run.")}>Queue supplier research</button>
        </div>
        <p className="mt-2 text-xs text-stone">Queueing only records the search. An admin starts it in Supplier Discovery. Search provider: {d.provider.automatic_ready ? "ready" : "not configured"}. Verified inventory offers now: {d.inventory.eligible}.</p>
      </div>
      <div className="rounded border border-line p-4 text-sm">
        <p className="label-mono text-stone">Candidates: supplier leads linked for review ({d.candidates.length})</p>
        {d.candidates.map((c) => <div key={c.id} className="mt-2 flex flex-wrap justify-between gap-2 border-t border-line pt-2 text-xs"><span><strong>{c.lead?.company ?? `Lead #${c.lead_id}`}</strong> · {c.lead?.city || "city unknown"}, {c.lead?.country || "country unknown"} · {(c.lead?.products ?? []).join(", ") || "no products listed"}</span><span className="text-stone">lead {c.lead?.status ?? "missing"}{c.lead?.linked_vendor_id ? " · supplier record exists" : " · not yet a supplier"}</span></div>)}
        {!d.candidates.length && <p className="mt-2 text-xs text-stone">No leads linked yet. Leads come from Supplier Discovery. Search existing leads below.</p>}
        {admin && ["Open", "Research queued", "Candidates found"].includes(d.status) && <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="text-xs text-stone">Find a discovery lead<input aria-label="Search discovery leads" className="field mt-1" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Company, product or city" /></label>
          <button className={btn} onClick={() => void api<{ items: Lead[] }>(`/${d.id}/leads?q=${encodeURIComponent(q)}`).then((r) => setLeads(r.items)).catch((e) => setError(String(e)))}>Search leads</button>
        </div>}
        {leads && <div className="mt-2">{leads.map((l) => <div key={l.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-2 text-xs"><span>{l.company} · {l.city || "?"}, {l.country || "?"} · {l.products.join(", ")}</span><button className={btn} disabled={busy || d.candidates.some((c) => c.lead_id === l.id)} onClick={() => void act(() => api<Detail>(`/${d.id}/candidates`, { lead_id: l.id, version: d.version }), "Lead linked for review.")}>{d.candidates.some((c) => c.lead_id === l.id) ? "Linked" : "Link lead"}</button></div>)}{!leads.length && <p className="text-xs text-stone">No discovery leads match. Run Supplier Discovery first.</p>}</div>}
      </div>
      {admin && d.transitions.length > 0 && <div className="rounded border border-line p-4 text-sm">
        <p className="label-mono text-stone">Move the request</p>
        <label className="mt-2 block text-xs text-stone">Reason (needed to close or cancel)<input aria-label="Sourcing status reason" className="field mt-1" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <div className="mt-3 flex flex-wrap gap-2">{d.transitions.map((s) => <button key={s} className={btn} disabled={busy} onClick={() => void act(() => api<Detail>(`/${d.id}/status`, { status: s, version: d.version, reason }), `Status is now ${s}.`)}>Mark: {s}</button>)}
          {d.status === "Offers verified" && <button className="btn btn-ink !h-9 text-xs" disabled={busy} onClick={() => void act(async () => { const r = await api<{ job: { id: number } }>(`/${d.id}/rematch`, { version: d.version }); onOpenJob(r.job.id); return null; }, "Matching queued again.")}>Re-run matching</button>}</div>
        {d.status !== "Offers verified" && <p className="mt-2 text-xs text-stone">Offers can be marked verified only when verified inventory exists. See <Link className="underline" href="/console/verified-inventory">Verified inventory</Link>. Re-run matching appears after that.</p>}
      </div>}
      <details className="text-xs"><summary>History ({d.events.length})</summary>{d.events.map((e) => <p key={e.id} className="mt-2">{fmtDateTime(e.created_at)} · {e.action}</p>)}</details>
    </section>}
  </div>;
}
