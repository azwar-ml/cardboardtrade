import Link from "next/link";
import { randomUUID } from "node:crypto";
import { notFound, redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { db, json } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { recordVersion, saveLegacy } from "@/lib/trade/legacy-actions";
import { LINES } from "@/lib/trade/catalog";
import { lanes } from "@/lib/trade/pricing";
import { PageHead, Panel, Pill, Td, Th, fmtDate, fmtDateTime, fmtInt, statusTone } from "@/components/console/ui";
import { Breadcrumbs, EmptyState, StatusBadge, SummaryStrip } from "@/components/console/workspace";
import { loadProfile } from "../data";

export const metadata = { title: "Buyer" };

async function save(id: number, version: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${id}`, {
    version, name:field("name"), country:field("country"), city:field("city"), industry:field("industry"),
    port_code:field("port"), interests:fd.getAll("interests").map(String), choice_pref:field("choice"),
    min_order_pcs:field("min"), incoterm:field("incoterm"), status:field("status"),
    blocked_reason:field("reason"), am_user_id:field("am"), notes:field("notes"),
  });
  revalidatePath(`/console/buyers/${id}`);
  redirect(`/console/buyers/${id}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function saveContact(buyerId: number, contactId: number | null, version: string | null, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${buyerId}/contacts${contactId ? "/" + contactId : ""}`, {
    version, name:field("name"), email:field("email"), title:field("title"),
    language:field(contactId ? "language" : "lang"), register:field("register"),
  });
  revalidatePath(`/console/buyers/${buyerId}`);
  redirect(`/console/buyers/${buyerId}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function addEvent(id: number, requestId: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${id}/activity`, {request_id:requestId, kind:field("kind"),
    line:field("line"), qty:field("qty"), at:field("at") || new Date().toISOString().slice(0,10),note:field("note")});
  revalidatePath(`/console/buyers/${id}`);
  redirect(`/console/buyers/${id}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

type B = { id: number; name: string; country: string; city: string | null; port_code: string | null; industry: string | null; interests: string; choice_pref: string; min_order_pcs: number | null; incoterm: string; status: string; blocked_reason: string | null; am_user_id: number | null; notes: string | null; is_demo: number };

export default async function Buyer({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{saveError?: string; saved?: string}> }) {
  const user = await requireUser("buyerWork");
  const id = Number((await params).id);
  const b = db().prepare("SELECT * FROM buyers WHERE id = ? AND is_demo=0").get(id) as B | undefined;
  if (!b) notFound();
  const {saveError,saved} = await searchParams;
  const version = recordVersion([b.name,b.country,b.city,b.industry,b.port_code,b.interests,b.choice_pref,b.min_order_pcs,
    b.incoterm,b.status,b.blocked_reason,b.am_user_id,b.notes]);
  const contacts = db().prepare("SELECT * FROM contacts WHERE buyer_id = ? ORDER BY primary_contact DESC, id").all(id) as { id: number; name: string; title: string | null; email: string; language: string; register: string; bounce: string; primary_contact: number }[];
  const events = db().prepare("SELECT * FROM buyer_events WHERE buyer_id = ? ORDER BY at DESC").all(id) as { id: number; kind: string; line: string; qty: number | null; at: string; note: string | null }[];
  const sent = db().prepare("SELECT m.id, m.status, m.sent_at, m.subject, s.id sid, s.name FROM sendout_messages m JOIN sendouts s ON s.id = m.sendout_id WHERE m.buyer_id = ? ORDER BY m.id DESC").all(id) as { id: number; status: string; sent_at: string | null; subject: string; sid: number; name: string }[];
  const users = db().prepare("SELECT id, name FROM users WHERE active = 1").all() as { id: number; name: string }[];
  const interests = json<string[]>(b.interests, []);
  const profile = loadProfile(id, user)!;
  const elig = profile.eligibility;
  return (
    <>
      {saveError && <p role="alert">{saveError}</p>}{saved && <p role="status">Buyer saved.</p>}
      <Breadcrumbs items={[{ label: "Buyers", href: "/console/buyers" }, { label: b.name }]} />
      <PageHead title={b.name} sub={`${b.industry ?? ""} · ${b.city ? b.city + ", " : ""}${b.country}`}>{b.is_demo ? <Pill tone="muted">demo buyer</Pill> : null}<Pill tone={statusTone(b.status)}>{b.status}</Pill></PageHead>
      <Panel className={"mb-4 p-4 " + (elig.allowed ? "" : "border-l-4 !border-l-[#b3261e]")}>
        <div className="flex flex-wrap items-center gap-3">
          <Pill tone={elig.allowed ? "good" : elig.kind === "demo" ? "muted" : "bad"}>{elig.label}</Pill>
          <p className="text-sm">{elig.reason}</p>
        </div>
        <p className="mt-2 text-[12.5px] text-stone">Rule: target buyers are in Gulf countries, the UK, the USA and the European Union. Country on file: <strong className="text-ink">{b.country || "not set"}</strong>.{!elig.allowed && elig.kind !== "demo" && elig.kind !== "blocked" ? " This buyer cannot be linked to an RFQ, matched or quoted unless the country on file is corrected." : ""}</p>
      </Panel>
      {profile.restricted && <p className="mb-3 text-sm text-stone">RFQ, matching, quotation and sourcing details are shown only to admins and to this buyer&apos;s account manager.</p>}
      <SummaryStrip items={[
        { label: "Enquiries", value: profile.enquiries.length },
        { label: "RFQs", value: profile.restricted ? "—" : profile.rfqs.length },
        { label: "Requirements", value: profile.restricted ? "—" : profile.matches.length },
        { label: "Shortlists", value: profile.restricted ? "—" : profile.matches.reduce((n, m) => n + m.shortlists, 0) },
        { label: "Quotations", value: profile.restricted ? "—" : profile.quotes.length },
        { label: "Sendouts", value: sent.length },
      ]} />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Panel className="min-w-0 p-5">
          <form action={save.bind(null,id,version)} className="grid gap-3 sm:grid-cols-2">
            <input type="hidden" name="id" value={b.id} />
            <div><label className="field-label">Company</label><input name="name" required defaultValue={b.name} className="field" /></div>
            <div><label className="field-label">Country</label><input name="country" required defaultValue={b.country} className="field" /></div>
            <div><label className="field-label">City</label><input name="city" defaultValue={b.city ?? ""} className="field" /></div>
            <div><label className="field-label">Industry</label><input name="industry" defaultValue={b.industry ?? ""} className="field" /></div>
            <div><label htmlFor="buyer-port" className="field-label">Destination port (optional)</label><select id="buyer-port" name="port" defaultValue={b.port_code ?? ""} className="field"><option value="">No port selected</option>{lanes().map((l) => <option key={l.code} value={l.code}>{l.port}, {l.country}</option>)}</select></div>
            <div><label className="field-label">Incoterm</label><select name="incoterm" defaultValue={b.incoterm} className="field"><option>CFR</option><option>FOB</option></select></div>
            <div><label className="field-label">Choice</label><select name="choice" defaultValue={b.choice_pref} className="field"><option value="mixed">Any choice</option><option value="1st">1st only</option><option value="2nd">2nd only</option></select></div>
            <div><label className="field-label">Min lot (pcs)</label><input name="min" type="number" defaultValue={b.min_order_pcs ?? ""} className="field" /></div>
            <div><label className="field-label">Status</label><select name="status" defaultValue={b.status} className="field">{["active", "prospect", ...(user.role === "admin" || b.status === "blocked" ? ["blocked"] : [])].map((s) => <option key={s}>{s}</option>)}</select></div>
            <div><label className="field-label">Block reason</label><input name="reason" defaultValue={b.blocked_reason ?? ""} className="field" /></div>
            <div><label className="field-label">Account manager</label><select name="am" defaultValue={b.am_user_id ?? ""} className="field">{users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></div>
            <div><label className="field-label">Notes</label><input name="notes" defaultValue={b.notes ?? ""} className="field" /></div>
            <fieldset className="sm:col-span-2"><legend className="field-label">Buys (preference signal)</legend><div className="flex flex-wrap gap-2">{LINES.map((l) => <label key={l} className="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-sm ring-1 ring-line"><input type="checkbox" name="interests" value={l} defaultChecked={interests.includes(l)} className="accent-accent" />{l}</label>)}</div></fieldset>
            <div className="sm:col-span-2">{user.role === "admin" && <button className="btn btn-ink">Save</button>}</div>
          </form>
        </Panel>
        <div className="min-w-0 space-y-6">
          <Panel className="min-w-0 overflow-x-auto">
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Contacts</p>
            <table className="w-full"><tbody>{contacts.map((c) => <tr key={c.id}><Td>{c.title ? c.title + " " : ""}{c.name}{c.primary_contact ? <span className="ml-1"><Pill tone="muted">primary</Pill></span> : null}<span className="block text-[12px] text-stone">{c.email}</span></Td><Td>{c.language} · {c.register}</Td><Td>{c.bounce !== "none" ? <Pill tone={c.bounce === "hard" ? "bad" : "warn"}>{c.bounce} bounce</Pill> : null}</Td></tr>)}</tbody></table>
            <div className="space-y-2 border-t border-line p-4">{user.role === "admin" && contacts.map((c) => <form key={`edit-${c.id}`} action={saveContact.bind(null,b.id,c.id,recordVersion([c.name,c.email,c.language,c.register]))} className="grid grid-cols-2 gap-2 rounded border border-line p-2">
              <input type="hidden" name="contact" value={c.id} /><input type="hidden" name="buyer" value={b.id} />
              <input aria-label="Contact name" name="name" required defaultValue={c.name} className="field text-sm" /><input aria-label="Contact email" name="email" type="email" required defaultValue={c.email} className="field text-sm" />
              <select aria-label="Language" name="language" defaultValue={c.language} className="field text-sm">{["EN", "DE", "FR", "AR"].map((l) => <option key={l}>{l}</option>)}</select>
              <div className="flex gap-2"><select aria-label="Register" name="register" defaultValue={c.register} className="field text-sm"><option>Formal</option><option>Informal</option></select><button className="btn btn-line !h-9 text-sm text-ink">Save contact</button></div>
            </form>)}</div>
            {user.role === "admin" && <form action={saveContact.bind(null,b.id,null,null)} className="grid grid-cols-2 gap-2 border-t border-line p-4">
              <input type="hidden" name="id" value={b.id} />
              <input name="name" required placeholder="Name" className="field text-sm" /><input name="email" type="email" required placeholder="Email" className="field text-sm" />
              <select name="title" className="field text-sm"><option value="">Title</option><option>Mr.</option><option>Ms.</option></select>
              <div className="flex gap-2"><select name="lang" className="field text-sm">{["EN", "DE", "FR", "AR"].map((l) => <option key={l}>{l}</option>)}</select><select name="register" className="field text-sm"><option>Formal</option><option>Informal</option></select></div>
              <button className="btn btn-line col-span-2 !h-10 text-ink">Add contact</button>
            </form>}
          </Panel>
          <Panel className="min-w-0 overflow-x-auto">
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Purchase & RFQ history (drives matching signals)</p>
            <table className="w-full"><tbody>{events.map((e) => <tr key={e.id}><Td><Pill tone={e.kind === "purchase" ? "good" : "info"}>{e.kind}</Pill></Td><Td>{e.line}</Td><Td className="text-right tabular-nums">{fmtInt(e.qty)} pcs</Td><Td className="text-stone">{fmtDate(e.at)}</Td></tr>)}</tbody></table>
            {user.role === "admin" && <form action={addEvent.bind(null,b.id,randomUUID())} className="grid grid-cols-2 gap-2 border-t border-line p-4">
              <input type="hidden" name="id" value={b.id} />
              <select name="kind" className="field text-sm"><option value="purchase">Purchase</option><option value="rfq">RFQ</option></select>
              <select name="line" className="field text-sm">{LINES.map((l) => <option key={l}>{l}</option>)}</select>
              <input name="qty" type="number" placeholder="Qty pcs" className="field text-sm" /><input name="at" type="date" className="field text-sm" />
              <button className="btn btn-line col-span-2 !h-10 text-ink">Log event</button>
            </form>}
          </Panel>
          <Panel className="min-w-0 overflow-x-auto">
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Sendouts received</p>
            <table className="w-full"><thead><tr><Th>Sendout</Th><Th>Status</Th><Th>Sent</Th></tr></thead><tbody>{sent.map((m) => <tr key={m.id}><Td><Link href={`/console/sendouts/${m.sid}/send`} className="underline">{m.name}</Link></Td><Td><Pill tone={statusTone(m.status)}>{m.status}</Pill></Td><Td className="text-stone">{fmtDateTime(m.sent_at)}</Td></tr>)}</tbody></table>
            {!sent.length && <p className="px-4 py-5 text-sm text-stone">Nothing sent yet.</p>}
          </Panel>
        </div>
      </div>
      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel className="min-w-0 overflow-x-auto">
          <p className="label-mono border-b border-line px-4 py-3 text-stone">Enquiries</p>
          <table className="w-full"><tbody>{profile.enquiries.map((e) => <tr key={e.id}><Td><Link href={`/console/enquiries/${encodeURIComponent(e.id)}`} className="underline">{e.product || e.subject || "Enquiry"}</Link><span className="block text-[12px] text-stone">{e.quantity ?? "Quantity not given"} · {e.email}</span></Td><Td className="text-stone">{fmtDate(e.received_at)}</Td><Td>{e.rfq_id ? <Pill tone="info">RFQ created</Pill> : <Pill tone="muted">No RFQ</Pill>}</Td></tr>)}</tbody></table>
          {!profile.enquiries.length && <EmptyState title="No enquiries">Enquiries are matched to this buyer by company name or contact email.</EmptyState>}
        </Panel>
        <Panel className="min-w-0 overflow-x-auto">
          <p className="label-mono border-b border-line px-4 py-3 text-stone">RFQs</p>
          <table className="w-full"><tbody>{profile.rfqs.map((r) => <tr key={r.id}><Td><Link href={`/console/admin/agents/buyer-rfq?rfq=${encodeURIComponent(r.id)}`} className="font-mono text-[12px] underline">{r.id}</Link><span className="block text-[12px] text-stone">{r.subject || "No subject"}</span></Td><Td><StatusBadge status={r.state} /></Td><Td>{r.linked ? <Pill tone="good">linked</Pill> : <Pill tone="warn" title="Same contact email, but the RFQ is not linked to this buyer">email match only</Pill>}</Td></tr>)}</tbody></table>
          {!profile.rfqs.length && <EmptyState title="No RFQs">An RFQ appears here once it is linked to this buyer in RFQ Triage.</EmptyState>}
        </Panel>
        <Panel className="min-w-0 overflow-x-auto">
          <p className="label-mono border-b border-line px-4 py-3 text-stone">Match results</p>
          <table className="w-full"><tbody>{profile.matches.map((m) => <tr key={m.id}><Td><Link href="/console/admin/agents/buyer-matching" className="underline">{m.product}</Link><span className="block text-[12px] text-stone">{m.quantity ?? "—"} · requirement #{m.id}</span></Td><Td>{m.job_id ? <><StatusBadge status={m.job_status} /><span className="block text-[12px] text-stone">{m.code ? m.code.replaceAll("_", " ").toLowerCase() : ""}</span></> : <Pill tone="muted">not matched</Pill>}</Td><Td className="text-[12px]">{m.shortlists ? `${m.shortlists} shortlist${m.shortlists > 1 ? "s" : ""}` : "no shortlist"}{m.sourcing_id ? <span className="block text-stone">sourcing #{m.sourcing_id}: {m.sourcing_status}</span> : null}</Td></tr>)}</tbody></table>
          {!profile.matches.length && <EmptyState title="No match results">Requirements prepared from this buyer&apos;s RFQs and enquiries show here after they are matched.</EmptyState>}
        </Panel>
        <Panel className="min-w-0 overflow-x-auto">
          <p className="label-mono border-b border-line px-4 py-3 text-stone">Quotation history</p>
          <table className="w-full"><tbody>{profile.quotes.map((q) => <tr key={q.id}><Td>Sales record #{q.id}<span className="block text-[12px] text-stone">from shortlist #{q.shortlist_id}</span></Td><Td><StatusBadge status={q.status} /></Td><Td className="text-stone">{fmtDate(q.created_at)}</Td></tr>)}</tbody></table>
          {!profile.quotes.length && <EmptyState title="No quotations" actions={<Link href="/console/admin/agents/buyer-discovery?tab=Export%20Quotations" className="btn">Open export quotations</Link>}>A quotation needs an approved, complete shortlist for this buyer.</EmptyState>}
        </Panel>
        <Panel className="min-w-0 overflow-x-auto lg:col-span-2">
          <p className="label-mono border-b border-line px-4 py-3 text-stone">Matching activity (audit)</p>
          <table className="w-full"><tbody>{profile.audit.map((a) => <tr key={a.id}><Td>{a.action}</Td><Td className="text-stone">{fmtDateTime(a.created_at)}</Td></tr>)}</tbody></table>
          {!profile.audit.length && <p className="px-4 py-5 text-sm text-stone">No matching activity recorded for this buyer.</p>}
        </Panel>
      </div>
    </>
  );
}
